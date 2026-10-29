"""The n8n workflows are generated from n8n/build_workflows.py and must verify the backend's
signature (PRD S12, rule 17). The JS verifier is run under Node against signatures made by the
Python backend, so the two sides cannot drift apart."""

import importlib.util
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from backend.app.services import events

N8N = Path(__file__).resolve().parents[2] / "n8n"
SECRET = "n8n-test-secret"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_workflows", N8N / "build_workflows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_workflows_are_up_to_date():
    for name, text in load_builder().render().items():
        assert (N8N / "workflows" / name).read_text(encoding="utf-8") == text, (
            f"{name} is stale: run python n8n/build_workflows.py"
        )


def test_every_event_type_has_a_workflow_on_the_right_path():
    paths = {}
    for name in ("otp-email.json", "summary-email.json", "handoff-alert.json"):
        flow = json.loads((N8N / "workflows" / name).read_text(encoding="utf-8"))
        (hook,) = [n for n in flow["nodes"] if n["type"] == "n8n-nodes-base.webhook"]
        paths[hook["parameters"]["path"]] = name
    for event_type in ("otp.requested", "conversation.summary", "handoff.created"):
        assert events.PATHS[event_type] in paths


@pytest.mark.parametrize("name", ["otp-email.json", "summary-email.json", "handoff-alert.json"])
def test_the_signature_check_runs_right_after_the_webhook_and_answers_last(name):
    flow = json.loads((N8N / "workflows" / name).read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in flow["nodes"]}
    hook = next(n for n in flow["nodes"] if n["type"] == "n8n-nodes-base.webhook")
    # Nothing but the verifier is wired to the webhook, so no step can act on an unsigned call.
    (next_hop,) = flow["connections"][hook["name"]]["main"][0]
    assert nodes[next_hop["node"]]["type"] == "n8n-nodes-base.code"
    assert "sameString(expected, signature)" in nodes[next_hop["node"]]["parameters"]["jsCode"]
    assert hook["parameters"]["responseMode"] == "lastNode"  # a failed send is a failed call
    assert hook["parameters"]["options"]["rawBody"] is True


def test_workflows_hold_no_secret():
    secret_markers = ("sk-", "bot" + "token", SECRET)
    for path in (N8N / "workflows").glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(m in text for m in secret_markers)
        assert "PASTE_N8N_WEBHOOK_SECRET_HERE" in text or path.name == "keep-alive.json"


HARNESS = """
const fs = require('fs');
const [code, secret, headers, body] = JSON.parse(fs.readFileSync(0, 'utf8'));
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const run = new AsyncFunction('$input', '$env', code);
const self = { helpers: { getBinaryDataBuffer: async () => Buffer.from(body, 'utf8') } };
const input = { first: () => ({ json: { headers } }) };
const env = secret ? { KOTHABOT_WEBHOOK_SECRET: secret } : {};
run.call(self, input, env)
  .then((out) => console.log(JSON.stringify(out)))
  .catch((e) => { console.log('ERROR ' + e.message); });
"""


def run_verifier(tmp_path, secret, headers, body):
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    code = (N8N / "verify_signature.js").read_text(encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness)],
        input=json.dumps([code, secret, headers, body]),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    return result.stdout.strip()


def signed(secret=SECRET, ts=None, data=None):
    body = events.canonical_json(events.envelope("otp.requested", "e-1", data or {"x": "বাংলা"}))
    ts = int(time.time()) if ts is None else ts
    headers = {
        "x-kothabot-timestamp": str(ts),
        "x-kothabot-signature": events.sign(secret, ts, body),
    }
    return headers, body


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@needs_node
@pytest.mark.parametrize("secret", [SECRET, "k" * 100])
def test_the_js_verifier_matches_python_hmac_for_long_keys_and_bodies(tmp_path, secret):
    # >64-byte key and a multi-block body exercise the paths the short happy case skips
    headers, body = signed(secret=secret, data={"x": "বাংলা" * 80})
    assert json.loads(run_verifier(tmp_path, secret, headers, body)) == [{"json": json.loads(body)}]


@needs_node
def test_the_js_verifier_accepts_what_the_backend_signs(tmp_path):
    headers, body = signed()
    out = run_verifier(tmp_path, SECRET, headers, body)
    assert json.loads(out) == [{"json": json.loads(body)}]


@needs_node
@pytest.mark.parametrize(
    "case", ["wrong_secret", "tampered_body", "old_timestamp", "unsigned", "placeholder_secret"]
)
def test_the_js_verifier_refuses_everything_else(tmp_path, case):
    headers, body = signed()
    secret = SECRET
    if case == "wrong_secret":
        secret = "another-secret"
    elif case == "tampered_body":
        body = body.replace("e-1", "e-2")
    elif case == "old_timestamp":
        headers, body = signed(ts=int(time.time()) - 3600)
    elif case == "unsigned":
        headers = {}
    elif case == "placeholder_secret":
        secret = ""  # nothing configured: the pasted placeholder must not match
    assert run_verifier(tmp_path, secret, headers, body).startswith("ERROR")


# --- the combined workflow (one file to import) ----------------------------------------------


def combined_flow():
    return json.loads((N8N / "workflows" / "kothabot-all.json").read_text(encoding="utf-8"))


def test_combined_names_are_unique_and_connections_point_at_real_nodes():
    flow = combined_flow()
    names = [n["name"] for n in flow["nodes"]]
    assert len(names) == len(set(names))
    assert len({n["id"] for n in flow["nodes"]}) == len(flow["nodes"])
    for src, link in flow["connections"].items():
        assert src in names
        assert all(c["node"] in names for c in link["main"][0])


def test_combined_has_every_webhook_verified_first_and_every_section_labelled():
    flow = combined_flow()
    nodes = {n["name"]: n for n in flow["nodes"]}
    hooks = [n for n in flow["nodes"] if n["type"] == "n8n-nodes-base.webhook"]
    assert sorted(h["parameters"]["path"] for h in hooks) == [
        "kothabot-handoff",
        "kothabot-otp",
        "kothabot-summary",
    ]
    for hook in hooks:
        (hop,) = flow["connections"][hook["name"]]["main"][0]
        assert "sameString(expected, signature)" in nodes[hop["node"]]["parameters"]["jsCode"]
    notes = " ".join(
        n["parameters"]["content"]
        for n in flow["nodes"]
        if n["type"] == "n8n-nodes-base.stickyNote"
    )
    for title in ("Handoff alert", "Summary email", "OTP email", "Keep-alive"):
        assert title in notes


def test_combined_ships_keep_alive_disabled_and_everything_else_enabled():
    for node in combined_flow()["nodes"]:
        should_be_off = node["name"].startswith("Keep-alive - ") and "note" not in node["name"]
        assert bool(node.get("disabled")) == should_be_off, node["name"]
