"""Builds the importable n8n workflows in n8n/workflows/ (run: python n8n/build_workflows.py).

Generated, not hand-edited, so the signature check is one shared file (verify_signature.js) and
cannot drift between workflows. A test fails when the committed JSON is out of date.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "workflows"
VERIFY_JS = (HERE / "verify_signature.js").read_text(encoding="utf-8")
VERIFY = "Verify signature"


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"kothabot/{name}"))


def _node(name: str, type_: str, version: float, params: dict, x: int) -> dict:
    return {
        "id": _id(name + type_ + str(x)),
        "name": name,
        "type": type_,
        "typeVersion": version,
        "position": [x, 300],
        "parameters": params,
    }


def _signed_webhook(title: str, path: str, steps: list[dict]) -> dict:
    """Webhook -> Verify signature -> steps..., answering only after the last step succeeded, so
    a failed email or Telegram send reaches the backend as an error and is retried."""
    webhook = _node(
        "Webhook",
        "n8n-nodes-base.webhook",
        2,
        {
            "httpMethod": "POST",
            "path": path,
            "responseMode": "lastNode",
            "options": {"rawBody": True},
        },
        0,
    )
    webhook["webhookId"] = _id(path)
    verify = _node(VERIFY, "n8n-nodes-base.code", 2, {"jsCode": VERIFY_JS}, 240)
    nodes = [webhook, verify]
    for i, step in enumerate(steps, start=2):
        step["position"] = [240 * i, 300]
        nodes.append(step)
    connections = {
        a["name"]: {"main": [[{"node": b["name"], "type": "main", "index": 0}]]}
        for a, b in zip(nodes, nodes[1:], strict=False)
    }
    return _workflow(title, nodes, connections)


def _workflow(title: str, nodes: list[dict], connections: dict) -> dict:
    return {
        "name": title,
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "meta": {"templateCredsSetupCompleted": False},
    }


def otp_email() -> dict:
    send = _node(
        "Send code email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: আপনার যাচাই কোড / your verification code",
            "emailFormat": "text",
            "text": (
                "=আপনার কোড: {{ $json.data.code }}\n"
                "Your code: {{ $json.data.code }}\n\n"
                "{{ $json.data.valid_minutes }} মিনিট পর্যন্ত চলবে। কাউকে বলবেন না।\n"
                "Valid for {{ $json.data.valid_minutes }} minutes. Never share it."
            ),
            "options": {},
        },
        480,
    )
    return _signed_webhook("KothaBot - OTP email", "kothabot-otp", [send])


def summary_email() -> dict:
    send = _node(
        "Send summary email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: আপনার কথোপকথনের সারসংক্ষেপ / conversation summary",
            "emailFormat": "text",
            "text": (
                "={{ $json.data.summary }}\n\n"
                "Order: {{ $json.data.order_id }}\n"
                "{{ $json.data.follow_up_needed ? 'আমাদের একজন কর্মী আপনার সাথে যোগাযোগ করবেন। / "
                "A team member will follow up.' : '' }}"
            ),
            "options": {},
        },
        480,
    )
    return _signed_webhook("KothaBot - summary email", "kothabot-summary", [send])


def approval_email() -> dict:
    send = _node(
        "Send decision email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: আপনার অনুরোধের সিদ্ধান্ত / decision on your request",
            "emailFormat": "text",
            "text": (
                "=অর্ডার {{ $json.data.order_id }}: আপনার "
                "{{ {refund: 'রিফান্ড', partial_refund: 'আংশিক রিফান্ড', discount: 'ডিসকাউন্ট'}"
                "[$json.data.type] }} অনুরোধ ({{ $json.data.amount_bdt }} টাকা) "
                "{{ $json.data.status === 'approved' ? 'অনুমোদিত হয়েছে' : 'অনুমোদিত হয়নি' }}।\n"
                "Order {{ $json.data.order_id }}: your "
                "{{ String($json.data.type).replace('_', ' ') }} request "
                "({{ $json.data.amount_bdt }} BDT) was {{ $json.data.status }}.\n\n"
                "{{ $json.data.status === 'approved' ? 'পরের ধাপ আমরা শিগগির জানাব। / "
                "We will follow up with the next steps.' : 'প্রশ্ন থাকলে আমাদের সাথে যোগাযোগ "
                "করুন। / Please contact us with any questions.' }}"
            ),
            "options": {},
        },
        480,
    )
    return _signed_webhook("KothaBot - approval decision email", "kothabot-approval", [send])


def handoff_alert() -> dict:
    send = _node(
        "Telegram alert",
        "n8n-nodes-base.telegram",
        1.2,
        {
            "resource": "message",
            "operation": "sendMessage",
            "chatId": "REPLACE_WITH_TELEGRAM_CHAT_ID",
            # HTML mode with the customer-written reason escaped, so it cannot inject markup and
            # an underscore or asterisk cannot make Telegram reject the message.
            "text": (
                "=Handoff #{{ $json.data.ticket_id }} ({{ $json.data.channel }})\n"
                "Order: {{ $json.data.order_id || 'not verified' }}\n"
                "Reason: {{ String($json.data.reason).replace(/&/g, '&amp;')"
                ".replace(/</g, '&lt;').replace(/>/g, '&gt;') }}"
            ),
            "additionalFields": {"appendAttribution": False, "parse_mode": "HTML"},
        },
        480,
    )
    return _signed_webhook("KothaBot - handoff alert", "kothabot-handoff", [send])


def keep_alive() -> dict:
    trigger = _node(
        "Every 10 minutes",
        "n8n-nodes-base.scheduleTrigger",
        1.2,
        {"rule": {"interval": [{"field": "minutes", "minutesInterval": 10}]}},
        0,
    )
    ping = _node(
        "GET /health",
        "n8n-nodes-base.httpRequest",
        4.2,
        {"method": "GET", "url": "REPLACE_WITH_BACKEND_URL/health", "options": {"timeout": 30000}},
        240,
    )
    connections = {
        trigger["name"]: {"main": [[{"node": ping["name"], "type": "main", "index": 0}]]}
    }
    return _workflow("KothaBot - keep-alive", [trigger, ping], connections)


WORKFLOWS = {
    "otp-email.json": otp_email,
    "summary-email.json": summary_email,
    "handoff-alert.json": handoff_alert,
    "approval-email.json": approval_email,
    "keep-alive.json": keep_alive,
}

ROW_HEIGHT = 420

# (label, builder, what the sticky note above the row says)
SECTIONS = [
    (
        "Handoff",
        handoff_alert,
        "## 1. Handoff alert (Telegram)\n"
        "Backend sends `handoff.created` the moment the agent opens a handoff ticket.\n\n"
        "**Setup:** secret in *Verify signature*; Telegram credential + Chat ID in "
        "*Telegram alert*.",
    ),
    (
        "Summary",
        summary_email,
        "## 2. Summary email (to the customer)\n"
        "Backend sends `conversation.summary` after a conversation ends "
        "(verified customers only).\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send summary email*.",
    ),
    (
        "OTP",
        otp_email,
        "## 3. OTP email (verification code)\n"
        "Backend sends `otp.requested` while the customer waits for the code. Never queued.\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send code email*.",
    ),
    (
        "Approval",
        approval_email,
        "## 4. Approval decision email (to the customer)\n"
        "Backend sends `approval.decided` when an admin approves or rejects a refund or "
        "discount request.\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send decision email*.",
    ),
    (
        "Keep-alive",
        keep_alive,
        "## 5. Keep-alive (OFF for now)\n"
        "Pings the backend `/health` every 10 minutes so the free server and Supabase stay "
        "awake.\n\n"
        "**Setup:** after the backend is deployed, put its URL in *GET /health*, then select "
        "both nodes and press `D` to enable them.",
    ),
]

README_NOTE = (
    "## KothaBot: all n8n workflows in one\n"
    "n8n only receives signed events from the backend; it never reads the database.\n\n"
    "1. Same secret as the backend's `N8N_WEBHOOK_SECRET` in the four *Verify signature* "
    "nodes (replace `PASTE_N8N_WEBHOOK_SECRET_HERE`).\n"
    "2. Credentials: Telegram (section 1), SMTP (sections 2, 3 and 4).\n"
    "3. Save, then switch the workflow to **Active**.\n\n"
    "Generated by n8n/build_workflows.py; do not edit by hand."
)


def _sticky(name: str, content: str, y: int, height: int = 190) -> dict:
    params = {"content": content, "width": 1100, "height": height, "color": 4}
    node = _node(name, "n8n-nodes-base.stickyNote", 1, params, -80)
    node["position"] = [-80, y]
    return node


def combined() -> dict:
    """The four workflows on one canvas, each row under a sticky note saying what it is. Node
    names get a section prefix so they stay unique; the keep-alive row ships disabled."""
    nodes: list[dict] = [_sticky("Read me", README_NOTE, -520, height=260)]
    connections: dict = {}
    for row, (label, build, note) in enumerate(SECTIONS):
        flow = build()
        top = row * ROW_HEIGHT - 200
        nodes.append(_sticky(f"{label} - note", note, top))
        rename = {n["name"]: f"{label} - {n['name']}" for n in flow["nodes"]}
        for node in flow["nodes"]:
            node = {**node, "name": rename[node["name"]]}
            node["id"] = _id(node["name"])
            node["position"] = [node["position"][0], top + 260]
            if label == "Keep-alive":
                node["disabled"] = True
            nodes.append(node)
        for src, link in flow["connections"].items():
            connections[rename[src]] = {
                "main": [[{**c, "node": rename[c["node"]]} for c in link["main"][0]]]
            }
    return _workflow("KothaBot - all workflows", nodes, connections)


def render() -> dict[str, str]:
    files = {name: build() for name, build in WORKFLOWS.items()}
    files["kothabot-all.json"] = combined()
    return {
        name: json.dumps(flow, indent=2, ensure_ascii=False) + "\n" for name, flow in files.items()
    }


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, text in render().items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print("wrote", OUT / name)
