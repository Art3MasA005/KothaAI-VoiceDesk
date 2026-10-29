"""M5 gate, first half (PRD S11, F6): a viewer sees only redacted data.

A whole conversation is driven through the real endpoints and services with a phone number and
an email address in everything the customer says. Then, signed in as a viewer, every table and
view the viewer can read is scanned for them. The metrics view is checked at the same time.
"""

import json
import re

import asyncpg
from agent_helpers import order_with_status, verified_session
from fakes import ScriptedLLM, say

from backend.app.config import Settings
from backend.app.services import postprocess

PHONE = "01710009999"
EMAIL = "rahim.test@gmail.com"
SAID = f"আমার নম্বর {PHONE}, ইমেইল {EMAIL}। My number is {PHONE}."
RAW_PHONE = re.compile(r"(?<!\d)(?:\+?88)?01[3-9]\d{8}(?!\d)")
RAW_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


async def leaky_conversation(client, aconn, factory) -> None:
    """Everything the customer types carries PII, and so does the model's summary."""
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    for speaker, text in [("customer", SAID), ("agent", "ঠিক আছে।"), ("customer", SAID)]:
        r = await client.post(
            "/agent/v1/transcript", json={"speaker": speaker, "text": text}, headers=headers
        )
        assert r.status_code == 200, r.text
    await client.post("/agent/v1/handoff", json={"reason": SAID}, headers=headers)
    await client.post(
        "/agent/v1/approvals", json={"type": "refund", "reason": SAID}, headers=headers
    )
    await client.post("/agent/v1/kb/search", json={"query": SAID}, headers=headers)
    await client.post("/agent/v1/sessions/end", headers=headers)
    summary = {
        "summary": f"Customer gave {PHONE} and {EMAIL}.",
        "intent": "refund_request",
        "resolved": False,
        "follow_up_needed": True,
        "language": "bn",
    }
    settings = Settings(_env_file=None, shop_domain="deshibazar.example")
    llm = ScriptedLLM(say(json.dumps(summary)))
    assert await postprocess.process_pending(factory, llm, settings) == 1


async def as_viewer(aconn) -> None:
    claims = json.dumps({"app_metadata": {"role": "viewer"}})
    await aconn.execute("select set_config('request.jwt.claims', $1, true)", claims)
    await aconn.execute("set local role authenticated")


async def readable_relations(aconn) -> dict[str, list[asyncpg.Record]]:
    names = [
        r["table_name"]
        for r in await aconn.fetch(
            "select table_name from information_schema.tables where table_schema = 'public'"
        )
    ]
    readable = {}
    for name in names:
        try:
            async with aconn.transaction():  # a savepoint: a refused read does not end the test
                readable[name] = await aconn.fetch(f'select * from public."{name}"')
        except asyncpg.InsufficientPrivilegeError:
            continue
    return readable


async def test_a_viewer_finds_no_phone_number_or_email_anywhere(client, aconn, factory):
    await leaky_conversation(client, aconn, factory)
    # The raw values really are in the database, in the one place staff can never read.
    assert await aconn.fetchval("select count(*) from customers where email like '%@%'") > 0

    await as_viewer(aconn)
    readable = await readable_relations(aconn)

    # The viewer does see the conversation; that is what makes the scan meaningful.
    for name in ("transcripts", "tool_calls", "tickets", "call_outcomes", "call_sessions"):
        assert readable.get(name), f"viewer should read {name}"
    for name in ("customers", "customers_masked", "orders", "otp_challenges", "outbound_events"):
        assert not readable.get(name), f"viewer must not read {name}"
    leaks = [
        (name, column, str(value)[:80])
        for name, rows in readable.items()
        for row in rows
        for column, value in row.items()
        if value is not None and (RAW_PHONE.search(str(value)) or RAW_EMAIL.search(str(value)))
    ]
    assert leaks == []


async def test_metrics_count_conversations_resolution_handoffs_and_latency(client, aconn, factory):
    await leaky_conversation(client, aconn, factory)  # one chat-less voice session, handed off
    resolved = await aconn.fetchval(
        "insert into call_sessions (channel) values ('chat') returning id"
    )
    await aconn.execute(
        "insert into call_outcomes (session_id, summary, intent, resolved, actions_taken, "
        "follow_up_needed) values ($1, 's', 'order_status', true, '[]', false)",
        resolved,
    )
    voice = await aconn.fetchval(
        "insert into call_sessions (channel) values ('voice') returning id"
    )
    for i, v2v in enumerate([900, 1100, 1500]):
        await aconn.execute(
            "insert into transcripts (session_id, turn_index, speaker, text_redacted, v2v_ms) "
            "values ($1, $2, 'agent', 'x', $3)",
            voice,
            i,
            v2v,
        )
    await aconn.execute("delete from call_sessions where started_at < now() - interval '1 day'")

    await as_viewer(aconn)
    row = await aconn.fetchrow(
        "select * from metrics_daily where day = (now() at time zone interval '+06:00')::date"
    )
    assert (row["conversations"], row["voice"], row["chat"]) == (3, 2, 1)
    # Two have an outcome: the leaky one (not resolved) and the chat (resolved).
    assert float(row["resolution_rate"]) == 0.5
    assert float(row["handoff_rate"]) == round(1 / 3, 3)
    assert row["median_v2v_ms"] == 1100


async def test_metrics_follow_rls_so_a_signed_in_non_staff_user_sees_nothing(aconn):
    await aconn.execute("insert into call_sessions (channel) values ('chat')")
    await aconn.execute("select set_config('request.jwt.claims', '{}', true)")
    await aconn.execute("set local role authenticated")
    assert await aconn.fetchval("select count(*) from metrics_daily") == 0
