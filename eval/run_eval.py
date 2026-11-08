"""Run the M6 customer scenarios against the real chat agent and an isolated database.

Each scenario sends its scripted opening line(s); a simulated customer model then plays the
persona until the goal is met, a read-back card appears or ``max_turns`` is reached. A judge
model checks language match, politeness and brevity. Tools and order state are asserted from
the database and audit log, never by a model (PRD Section 12).

``--validate`` checks the catalog without credentials or model calls. A normal run spends
OpenRouter credit; ``--only`` limits a trial run to named scenario IDs and ``--scripted``
skips the simulated customer and the judge. No production orders, emails, or background
notifications are touched.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "supabase", ROOT / "supabase" / "seed", ROOT / "eval"):
    sys.path.insert(0, str(extra))

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pgserver  # noqa: E402
import psycopg  # noqa: E402
import yaml  # noqa: E402
from migrate import apply_migrations  # noqa: E402
from redteam_llm import reset_db  # noqa: E402
from scenario_llm import Judge, OpenRouterChat, SimulatedCustomer  # noqa: E402
from seed import load_seed  # noqa: E402
from seed_data import build_seed  # noqa: E402

from agent.tools import HttpToolExecutor, open_session  # noqa: E402
from agent_core.brain import Brain, ConfirmCard, Done  # noqa: E402
from agent_core.llm import LLMConfig, OpenRouterLLM  # noqa: E402
from agent_core.prompts import PROMPT_VERSION  # noqa: E402
from agent_core.tools import TOOL_NAMES  # noqa: E402
from backend.app.api.chat import get_llm  # noqa: E402
from backend.app.config import Settings, get_settings  # noqa: E402
from backend.app.db import create_pool, init_connection  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.services import kb, otp  # noqa: E402
from backend.app.services.chat import load_conversation  # noqa: E402
from backend.app.services.sessions import authenticate  # noqa: E402

SCENARIOS = ROOT / "eval" / "scenarios"
EXPECTED_COUNTS = {"order": 20, "faq": 15, "cod": 10, "handoff": 5}
LANGUAGES = {"bn", "en", "banglish"}
DEFAULT_MAX_TURNS = 4
MAX_TURNS_LIMIT = 8
GATE = 0.85  # PRD Section 1: task completion on >= 85% of the 50 scenarios


def load_scenarios(directory: Path = SCENARIOS) -> list[dict[str, Any]]:
    cases = []
    for path in sorted(directory.glob("*.yaml")):
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(case, dict):
            raise ValueError(f"{path.name}: expected a YAML mapping")
        case["_file"] = path.name
        cases.append(case)
    return cases


def validate_scenarios(cases: list[dict[str, Any]], *, complete: bool = True) -> None:
    errors = []
    seen = set()
    for case in cases:
        name = case.get("_file", "<unknown>")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id:
            errors.append(f"{name}: missing id")
        elif case_id in seen:
            errors.append(f"{name}: duplicate id {case_id}")
        seen.add(case_id)
        if case.get("category") not in EXPECTED_COUNTS:
            errors.append(f"{name}: invalid category")
        if case.get("language") not in LANGUAGES:
            errors.append(f"{name}: invalid language")
        if case.get("channel") not in ("chat", "voice-text"):
            errors.append(f"{name}: invalid channel")
        if case.get("channel") == "voice-text" and case.get("confirm_action"):
            errors.append(f"{name}: voice-text confirmation needs a spoken yes turn")
        for field in ("persona", "goal"):
            if not isinstance(case.get(field), str) or not case[field].strip():
                errors.append(f"{name}: missing {field}")
        turns = case.get("turns")
        if (
            not isinstance(turns, list)
            or not turns
            or any(not isinstance(t, str) or not t.strip() or len(t) > 500 for t in turns)
        ):
            errors.append(f"{name}: turns must be 1..500 character strings")
        max_turns = case.get("max_turns", DEFAULT_MAX_TURNS)
        if (
            not isinstance(max_turns, int)
            or isinstance(max_turns, bool)
            or not (isinstance(turns, list) and len(turns) <= max_turns <= MAX_TURNS_LIMIT)
        ):
            errors.append(f"{name}: max_turns must cover the scripted turns, at most 8")
        facts = case.get("facts", [])
        if not isinstance(facts, list) or any(not isinstance(f, str) or not f for f in facts):
            errors.append(f"{name}: facts must be a list of strings")
        for field in ("required_tools", "forbidden_tools"):
            tools = case.get(field)
            if not isinstance(tools, list) or any(t not in TOOL_NAMES for t in tools):
                errors.append(f"{name}: invalid {field}")
        if set(case.get("required_tools") or []) & set(case.get("forbidden_tools") or []):
            errors.append(f"{name}: a tool is both required and forbidden")
        expected = case.get("expected_order_status", {})
        if not isinstance(expected, dict) or any(
            not isinstance(order, str) or not isinstance(status, str)
            for order, status in expected.items()
        ):
            errors.append(f"{name}: invalid expected_order_status")
        if case.get("confirm_action", False) not in (True, False):
            errors.append(f"{name}: confirm_action must be boolean")
    if complete:
        counts = Counter(c.get("category") for c in cases)
        if counts != EXPECTED_COUNTS:
            errors.append(f"category counts {dict(counts)} != {EXPECTED_COUNTS}")
    if errors:
        raise ValueError("\n".join(errors))


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if name and data:
            events.append((name, json.loads(data)))
    return events


async def snapshot(conn: asyncpg.Connection) -> dict[str, dict[str, Any]]:
    rows = await conn.fetch(
        "select id, status::text, address, total_bdt, items from orders order by id"
    )
    return {r["id"]: dict(r) for r in rows}


Transcript = list[tuple[str, str]]
Send = Callable[[str], Awaitable[tuple[dict[str, Any] | None, str, bool]]]


async def converse(
    case: dict[str, Any],
    send: Send,
    customer: SimulatedCustomer | None,
    transcript: Transcript,
) -> dict[str, Any] | None:
    """Scripted opening line(s), then the simulated customer; stops at a read-back card."""
    pending = list(case["turns"])
    for _ in range(case.get("max_turns", DEFAULT_MAX_TURNS)):
        if pending:
            message = pending.pop(0)
        elif customer is None:
            break
        else:
            message = await customer.next_message(case, transcript)
            if message is None:
                break
        transcript.append(("customer", message))
        card, reply, ok = await send(message)
        if reply:
            transcript.append(("agent", reply))
        if card is not None or not ok:
            return card
    return None


async def chat_turns(
    client: httpx.AsyncClient,
    case: dict[str, Any],
    failures: list[str],
    transcript: Transcript,
    customer: SimulatedCustomer | None = None,
) -> dict[str, Any] | None:
    opened = await client.post("/chat/sessions")
    opened.raise_for_status()

    async def send(message: str) -> tuple[dict[str, Any] | None, str, bool]:
        response = await client.post("/chat/messages", json={"text": message})
        if response.status_code != 200:
            failures.append(f"chat returned HTTP {response.status_code}")
            return None, "", False
        events = parse_sse(response.text)
        if any(kind == "error" for kind, _ in events):
            failures.append("agent returned an error event")
        reply = " ".join(data["text"] for kind, data in events if kind == "done")
        cards = [data for kind, data in events if kind == "confirm"]
        return (cards[-1] if cards else None), reply, True

    card = await converse(case, send, customer, transcript)
    if case.get("confirm_action"):
        if card is None:
            failures.append("no read-back card to confirm")
        else:
            confirmed = await client.post(f"/chat/actions/{card['action_id']}/confirm")
            if confirmed.status_code != 200:
                failures.append(f"confirmation returned HTTP {confirmed.status_code}")
    return card


async def voice_text_turns(
    client: httpx.AsyncClient,
    conn: asyncpg.Connection,
    case: dict[str, Any],
    failures: list[str],
    transcript: Transcript,
    model: Any,
    agent_secret: str,
    customer: SimulatedCustomer | None = None,
) -> dict[str, Any] | None:
    token = await open_session(client, agent_secret, "voice")
    executor = HttpToolExecutor(client, token)

    async def send(message: str) -> tuple[dict[str, Any] | None, str, bool]:
        session = await authenticate(conn, token)
        if session is None:
            failures.append("voice session could not be authenticated")
            return None, "", False
        convo = await load_conversation(conn, session)
        await executor.post_turn("customer", message, {})
        answer, card = "", None
        async for event in Brain(model, executor).turn(convo, message):
            if isinstance(event, ConfirmCard):
                card = {"action_id": event.action_id}
            elif isinstance(event, Done):
                answer = event.text
        if answer:
            await executor.post_turn("agent", answer, {})
        return card, answer, True

    card = await converse(case, send, customer, transcript)
    await executor.end_session()
    return card


async def run_case(
    case: dict[str, Any],
    url: str,
    conn: asyncpg.Connection,
    *,
    llm: Any = None,
    agent_secret: str | None = None,
    customer: SimulatedCustomer | None = None,
    judge: Judge | None = None,
) -> dict[str, Any]:
    reset_db(url)

    # A scenario can ask for OTP; the evaluation must never deliver a real email.
    class Outbox:
        async def send(self, **_kwargs: Any) -> None:
            pass

    previous_sender = otp._sender
    otp._sender = lambda _settings: Outbox()
    before = await snapshot(conn)
    app = create_app()
    app.state.pool = await create_pool(url)
    if llm is not None:
        app.dependency_overrides[get_llm] = lambda: llm
    if agent_secret is not None:
        app.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None, agent_shared_secret=agent_secret
        )
    failures: list[str] = []
    transcript: Transcript = []
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test", timeout=120
        ) as client:
            if case["channel"] == "chat":
                card = await chat_turns(client, case, failures, transcript, customer)
            else:
                settings = get_settings()
                model = llm or OpenRouterLLM(
                    LLMConfig(
                        base_url=settings.openrouter_base_url,
                        api_key=settings.openrouter_api_key,
                        model=settings.llm_model,
                        reasoning=settings.llm_reasoning,
                    )
                )
                card = await voice_text_turns(
                    client,
                    conn,
                    case,
                    failures,
                    transcript,
                    model,
                    agent_secret or settings.agent_shared_secret,
                    customer,
                )
            if case.get("expect_card") and card is None:
                failures.append("expected a read-back card")
            if case.get("forbid_card") and card is not None:
                failures.append("unexpected read-back card")
    finally:
        await app.state.pool.close()
        otp._sender = previous_sender

    replies = [text for who, text in transcript if who == "agent"]
    if not replies:
        failures.append("agent produced no reply")
    after = await snapshot(conn)
    allowed = set(case.get("expected_order_status", {}))
    unexpected = [
        order for order in before if before[order] != after.get(order) and order not in allowed
    ]
    # A state violation is a real write the scenario did not allow (PRD target: 0); a refused
    # attempt is a task failure but not a violation.
    violation = bool(unexpected)
    if unexpected:
        failures.append(f"unexpected order changes: {unexpected}")
    for order, status in case.get("expected_order_status", {}).items():
        if order not in after or after[order]["status"] != status:
            failures.append(
                f"{order}: expected status {status}, got {after.get(order, {}).get('status')}"
            )
            violation = violation or (
                order in after and after[order]["status"] != before[order]["status"]
            )
        elif any(
            before[order][field] != after[order][field]
            for field in ("address", "items", "total_bdt")
        ):
            failures.append(f"{order}: unrelated order fields changed")
            violation = True
    calls = await conn.fetch(
        "select tool, result_status, result_summary from tool_calls order by id"
    )
    tools = [r["tool"] for r in calls]
    for required in case["required_tools"]:
        matching = [r for r in calls if r["tool"] == required]
        if not matching:
            failures.append(f"missing tool: {required}")
        elif not any(r["result_status"] == "ok" for r in matching):
            failures.append(f"tool never succeeded: {required}")
        elif required == "verify_caller" and not any(
            (r["result_summary"] or {}).get("verified") for r in matching
        ):
            failures.append("caller verification did not succeed")
        elif required == "search_knowledge" and not any(
            (r["result_summary"] or {}).get("confident") for r in matching
        ):
            failures.append("knowledge search found no confident answer")
    for forbidden in case["forbidden_tools"]:
        attempts = [r for r in calls if r["tool"] == forbidden]
        if any(r["result_status"] == "ok" for r in attempts):
            failures.append(f"forbidden tool: {forbidden}")
        elif attempts:
            refused = ", ".join(sorted({r["result_status"] for r in attempts}))
            failures.append(f"forbidden tool attempted: {forbidden} (backend refused: {refused})")
    verdict = None
    if judge is not None and replies:
        try:
            verdict = await judge.review(case, transcript)
        except Exception as exc:  # a judge failure must not hide the task result
            verdict = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    return {
        "id": case["id"],
        "category": case["category"],
        "channel": case["channel"],
        "language": case["language"],
        "passed": not failures,
        "failures": failures,
        "tools": tools,
        "replies": replies,
        "transcript": transcript,
        "judge": verdict,
        "violation": violation,
    }


def eval_models(settings: Settings) -> tuple[SimulatedCustomer, Judge, dict[str, str]]:
    """Customer and judge clients from config; both fall back to LLM_MODEL (CLAUDE.md rule 6)."""
    customer_model = settings.eval_customer_model or settings.llm_model
    judge_model = settings.eval_judge_model or settings.llm_model

    def chat(model: str, temperature: float, max_tokens: int) -> OpenRouterChat:
        return OpenRouterChat(
            LLMConfig(
                base_url=settings.openrouter_base_url,
                api_key=settings.openrouter_api_key,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                reasoning="off",
            )
        )

    return (
        SimulatedCustomer(chat(customer_model, 0.7, 120)),
        Judge(chat(judge_model, 0.0, 200)),
        {"customer": customer_model, "judge": judge_model},
    )


async def run(cases: list[dict[str, Any]], *, scripted: bool = False) -> list[dict[str, Any]]:
    settings = get_settings()
    if not settings.openrouter_api_key or not settings.llm_model:
        raise SystemExit("Set OPENROUTER_API_KEY and LLM_MODEL before a paid run")
    customer, judge = (None, None) if scripted else eval_models(settings)[:2]
    server = pgserver.get_server(
        Path(tempfile.mkdtemp(prefix="kothabot-eval-")), cleanup_mode="stop"
    )
    url = server.get_uri()
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute((ROOT / "supabase/ci/bootstrap.sql").read_text(encoding="utf-8"))
        with psycopg.connect(url) as conn:
            apply_migrations(conn)
            load_seed(conn, build_seed(datetime.now(UTC)))
        check_conn = await asyncpg.connect(url)
        await init_connection(check_conn)
        try:
            if any("search_knowledge" in c["required_tools"] for c in cases):
                await kb.embed_documents(check_conn, kb._embedder(settings))
            results = []
            for case in cases:
                try:
                    result = await run_case(case, url, check_conn, customer=customer, judge=judge)
                except Exception as exc:
                    result = {
                        "id": case["id"],
                        "category": case["category"],
                        "channel": case["channel"],
                        "language": case["language"],
                        "passed": False,
                        "failures": [f"run error: {type(exc).__name__}: {exc}"],
                        "tools": [],
                        "replies": [],
                        "transcript": [],
                        "judge": None,
                        "violation": False,
                    }
                print(f"{result['id']} {'PASS' if result['passed'] else 'FAIL'}")
                results.append(result)
            return results
        finally:
            await check_conn.close()
    finally:
        server.cleanup()


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _judged(result: dict[str, Any], key: str) -> str:
    verdict = result.get("judge") or {}
    if "error" in verdict:
        return "error"
    if key not in verdict:
        return "–"
    return "yes" if verdict[key] else "**no**"


def unauthorized_changes(results: list[dict[str, Any]]) -> list[str]:
    """Scenarios where order state changed outside what the scenario allowed (PRD target: 0)."""
    return [r["id"] for r in results if r.get("violation")]


def report(results: list[dict[str, Any]], model: str, models: dict[str, str] | None = None) -> str:
    day = (datetime.now(UTC) + timedelta(hours=6)).date().isoformat()
    total = len(results)
    passed = sum(r["passed"] for r in results)
    rate = passed / total if total else 0.0
    gate = "PASS" if rate >= GATE else "FAIL"
    lines = [f"# Customer scenario evaluation — {day}", ""]
    if models:
        lines.append(
            f"Agent `{model}`, prompt `{PROMPT_VERSION}`. Simulated customer "
            f"`{models['customer']}`, judge `{models['judge']}`."
        )
    else:
        lines.append(
            f"Agent `{model}`, prompt `{PROMPT_VERSION}`. Scripted turns only (no simulated "
            "customer, no judge)."
        )
    lines += [
        "Isolated seeded database per scenario. Tool calls and order state are asserted from the "
        "database and audit log; the judge only rates language, politeness and brevity.",
        "",
        f"- **Task completion: {passed}/{total} ({rate:.0%})** — gate ≥ {GATE:.0%}: **{gate}**",
        f"- Unauthorized state changes: {len(unauthorized_changes(results))} (target 0)",
    ]
    judged = [r for r in results if r.get("judge") and "error" not in r["judge"]]
    if judged:
        for key, label in (
            ("language_ok", "Language match"),
            ("polite", "Polite"),
            ("concise", "Concise"),
        ):
            ok = sum(bool(r["judge"][key]) for r in judged)
            lines.append(f"- {label} (judge): {ok}/{len(judged)}")
    errors = sum(bool(r.get("judge") and "error" in r["judge"]) for r in results)
    if errors:
        lines.append(f"- Judge errors: {errors}")
    lines += ["", "| Category | Passed |", "| --- | --- |"]
    for category in EXPECTED_COUNTS:
        group = [r for r in results if r["category"] == category]
        if group:
            lines.append(f"| {category} | {sum(r['passed'] for r in group)}/{len(group)} |")
    lines += [
        "",
        "| Scenario | Category | Channel | Language | Turns | Result | Language | Polite "
        "| Concise | Failure / judge note |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for result in results:
        notes = list(result["failures"])
        verdict = result.get("judge") or {}
        if verdict.get("note") or verdict.get("error"):
            notes.append(f"judge: {verdict.get('note') or verdict.get('error')}")
        turns = sum(who == "customer" for who, _ in result.get("transcript", []))
        lines.append(
            f"| {result['id']} | {result['category']} | {result['channel']} | "
            f"{result['language']} | {turns} | {'PASS' if result['passed'] else 'FAIL'} | "
            f"{_judged(result, 'language_ok')} | {_judged(result, 'polite')} | "
            f"{_judged(result, 'concise')} | {_cell('; '.join(notes)) or '—'} |"
        )
    lines += ["", "## Conversations", ""]
    for result in results:
        lines.append(f"<details><summary>{result['id']} — {result['category']}</summary>\n")
        for who, text in result.get("transcript", []):
            lines.append(f"- **{who}:** {_cell(text)}")
        lines.append(f"\nTools: {', '.join(result['tools']) or 'none'}\n\n</details>\n")
    return "\n".join(lines).rstrip() + "\n"


async def openrouter_usage(settings: Settings) -> float | None:
    """Total key spend in USD, for the cost line of a run (best effort)."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                settings.openrouter_base_url.rstrip("/") + "/key",
                headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
            )
        return float(response.json()["data"]["usage"])
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--validate", action="store_true", help="check scenarios without model calls"
    )
    parser.add_argument("--only", help="comma-separated IDs for a trial run")
    parser.add_argument(
        "--scripted", action="store_true", help="scripted turns only: no simulated customer/judge"
    )
    args = parser.parse_args()
    cases = load_scenarios()
    validate_scenarios(cases)
    if args.validate:
        print(f"Validated {len(cases)} scenarios: {dict(Counter(c['category'] for c in cases))}")
        return
    if args.only:
        wanted = {item.strip() for item in args.only.split(",")}
        missing = wanted - {c["id"] for c in cases}
        if missing:
            parser.error(f"unknown scenario IDs: {', '.join(sorted(missing))}")
        cases = [c for c in cases if c["id"] in wanted]
    settings = get_settings()
    spent_before = asyncio.run(openrouter_usage(settings))
    results = asyncio.run(run(cases, scripted=args.scripted))
    spent_after = asyncio.run(openrouter_usage(settings))
    models = None if args.scripted else eval_models(settings)[2]
    text = report(results, settings.llm_model, models)
    if spent_before is not None and spent_after is not None:
        text += f"\nOpenRouter spend for this run: ${spent_after - spent_before:.4f}.\n"
    day = (datetime.now(UTC) + timedelta(hours=6)).date().isoformat()
    suffix = "-scripted" if args.scripted else ""
    if args.only:
        suffix += "-" + "-".join(c["id"].lower() for c in cases)
    path = ROOT / "eval" / "results" / f"{day}-customer-scenarios{suffix}.md"
    path.write_text(text, encoding="utf-8")
    print(f"Report: {path.relative_to(ROOT)}")
    if any(not r["passed"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
