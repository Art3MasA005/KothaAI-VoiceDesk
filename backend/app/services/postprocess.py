"""After a conversation ends: close idle sessions, write the summary and outcome, queue the
summary email (PRD F5, S12).

Runs from the background loop, never on the live path. Each finished session is claimed with an
atomic counter, so several workers or a restart never write it twice, and the model gets a few
tries before a plain fallback record is stored: a finished conversation always ends up recorded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any
from uuid import UUID

import asyncpg

from agent_core.llm import LLM, TextDelta
from agent_core.prompts import summary_prompt
from backend.app.config import Settings
from backend.app.models.outcome import ActionTaken, Outcome
from backend.app.services.events import enqueue
from backend.app.services.output import sanitize_agent_text
from backend.app.services.redaction import redact_text
from backend.app.services.tools import get_shop

logger = logging.getLogger("kothabot.postprocess")

MAX_MODEL_TRIES = 3
RETRY_AFTER = timedelta(seconds=30)
# Older finished sessions are left alone: after a long outage or a first start on a database full
# of old test sessions, summarizing them all would spend model credit and email customers about
# conversations that ended days ago.
SUMMARY_MAX_AGE = timedelta(hours=24)
# The model sees at most this much of a conversation; a chat is capped far below it anyway.
MAX_TRANSCRIPT_TURNS = 80
MAX_TURN_CHARS = 600

ConnFactory = Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]

FALLBACK_SUMMARY = "An automatic summary could not be written; please read the transcript."


async def close_idle_sessions(conn: asyncpg.Connection, idle: timedelta) -> int:
    """Mark sessions with no activity for `idle` as abandoned (a closed tab, a dead worker)."""
    rows = await conn.fetch(
        "with seen as ("
        "  select s.id, greatest(s.started_at,"
        "    coalesce((select max(created_at) from transcripts t where t.session_id = s.id),"
        "             s.started_at),"
        "    coalesce((select max(created_at) from tool_calls c where c.session_id = s.id),"
        "             s.started_at)) as last_seen"
        "  from call_sessions s where s.status = 'active') "
        "update call_sessions s set status = 'abandoned', ended_at = seen.last_seen "
        "from seen where s.id = seen.id and seen.last_seen < now() - $1::interval "
        "returning s.id",
        idle,
    )
    return len(rows)


def _transcript_text(turns: list[asyncpg.Record]) -> str:
    # The transcript is customer-controlled text. A closing tag inside it must not end the data
    # block early, so it is neutralised (rule 14).
    lines = [f"{t['speaker']}: {t['text_redacted'][:MAX_TURN_CHARS]}" for t in turns]
    return "\n".join(lines).replace("</transcript>", "<\\/transcript>")


def _json_object(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if 0 <= start < end else text


async def generate_outcome(llm: LLM, turns: list[asyncpg.Record]) -> Outcome:
    messages = [
        {"role": "system", "content": summary_prompt()},
        {"role": "user", "content": f"<transcript>\n{_transcript_text(turns)}\n</transcript>"},
    ]
    text = "".join([e.text async for e in llm.stream(messages, []) if isinstance(e, TextDelta)])
    return Outcome.model_validate_json(_json_object(text))


def _clean(outcome: Outcome, shop_domain: str) -> Outcome:
    """Defence in depth: whatever the model wrote, no contact detail or foreign link is stored."""
    summary = sanitize_agent_text(redact_text(outcome.summary), shop_domain)
    return outcome.model_copy(update={"summary": summary})


async def _actions_taken(conn: asyncpg.Connection, session_id: UUID) -> list[ActionTaken]:
    """From the audit trail and order history, never from the model's own account."""
    changes = await conn.fetch(
        "select event, order_id from order_events where session_id = $1 order by id", session_id
    )
    asked = await conn.fetch(
        "select distinct tool from tool_calls where session_id = $1 and result_status = 'ok' "
        "and tool in ('request_approval', 'request_human')",
        session_id,
    )
    return [
        ActionTaken(tool="order_change", detail=f"{c['event']} {c['order_id']}") for c in changes
    ] + [ActionTaken(tool=a["tool"]) for a in asked]


async def _store(
    conn: asyncpg.Connection, session_id: UUID, outcome: Outcome, settings: Settings
) -> None:
    async with conn.transaction():
        ticket_id = await conn.fetchval(
            "select id from tickets where session_id = $1 order by id limit 1", session_id
        )
        actions = await _actions_taken(conn, session_id)
        # A handoff always needs a person to act, whatever the model concluded.
        follow_up = outcome.follow_up_needed or ticket_id is not None
        stored = await conn.fetchval(
            "insert into call_outcomes (session_id, summary, intent, resolved, actions_taken, "
            "follow_up_needed, language, handoff_ticket_id) "
            "values ($1, $2, $3, $4, $5, $6, $7, $8) "
            "on conflict (session_id) do nothing returning session_id",
            session_id,
            outcome.summary,
            outcome.intent,
            outcome.resolved,
            [a.model_dump() for a in actions],
            follow_up,
            outcome.language,
            ticket_id,
        )
        if stored is None:
            return
        await conn.execute(
            "update call_sessions set language = $2 where id = $1", session_id, outcome.language
        )
        if ticket_id is not None:
            await conn.execute(
                "update tickets set summary = $2 where session_id = $1", session_id, outcome.summary
            )
        if outcome.intent == "no_conversation":
            return
        row = await conn.fetchrow(
            "select verified_order_id, channel::text from call_sessions where id = $1", session_id
        )
        await enqueue(
            conn,
            "conversation.summary",
            str(session_id),
            {
                "session_id": str(session_id),
                "order_id": row["verified_order_id"],
                "channel": row["channel"],
                **outcome.model_dump(),
                "follow_up_needed": follow_up,
                "actions_taken": [a.model_dump() for a in actions],
            },
        )


async def _claim(conn: asyncpg.Connection, session_id: UUID) -> int | None:
    """Take this session's turn at being summarized; None when someone else has it."""
    return await conn.fetchval(
        "update call_sessions set outcome_attempts = outcome_attempts + 1, "
        "outcome_attempted_at = now() where id = $1 "
        "and (outcome_attempted_at is null or outcome_attempted_at < now() - $2::interval) "
        "and not exists (select 1 from call_outcomes where session_id = $1) "
        "returning outcome_attempts",
        session_id,
        RETRY_AFTER,
    )


async def process_session(
    conn_factory: ConnFactory, llm: LLM, settings: Settings, session_id: UUID
) -> bool:
    """Write one session's record. False when the model failed and a retry is due."""
    async with conn_factory() as conn:
        attempt = await _claim(conn, session_id)
        if attempt is None:
            return True
        turns = await conn.fetch(
            "select speaker, text_redacted from ("
            "  select turn_index, speaker, text_redacted from transcripts where session_id = $1"
            "  order by turn_index desc limit $2) t order by turn_index",
            session_id,
            MAX_TRANSCRIPT_TURNS,
        )
    if not any(t["speaker"] == "customer" for t in turns):
        outcome = Outcome(
            summary="The customer did not say anything.",
            intent="no_conversation",
            resolved=False,
            follow_up_needed=False,
            language="bn",
        )
    elif attempt > MAX_MODEL_TRIES:
        outcome = Outcome(
            summary=FALLBACK_SUMMARY,
            intent="other",
            resolved=False,
            follow_up_needed=True,
            language="bn",
        )
    else:
        try:
            outcome = _clean(await generate_outcome(llm, turns), settings.shop_domain)
        except Exception as exc:  # network, timeout, or a reply that is not the schema
            logger.warning("summary attempt %d failed: %s", attempt, type(exc).__name__)
            return False
    async with conn_factory() as conn:
        await _store(conn, session_id, outcome, settings)
    return True


async def process_pending(
    conn_factory: ConnFactory,
    llm: LLM,
    settings: Settings,
    limit: int = 5,
    max_age: timedelta = SUMMARY_MAX_AGE,
) -> int:
    """Summarize recently finished sessions with no outcome yet. Returns how many were recorded."""
    async with conn_factory() as conn:
        ids = [
            r["id"]
            for r in await conn.fetch(
                "select s.id from call_sessions s where s.status <> 'active' "
                "and s.outcome_attempts <= $1 "
                "and (s.outcome_attempted_at is null "
                "     or s.outcome_attempted_at < now() - $2::interval) "
                "and s.ended_at > now() - $4::interval "
                "and not exists (select 1 from call_outcomes o where o.session_id = s.id) "
                "order by s.ended_at limit $3",
                MAX_MODEL_TRIES,
                RETRY_AFTER,
                limit,
                max_age,
            )
        ]
    done = 0
    for session_id in ids:
        try:
            done += await process_session(conn_factory, llm, settings, session_id)
        except Exception:  # one bad session must not stop the rest
            logger.exception("could not record session %s", session_id)
    return done


async def enrich_for_delivery(
    conn: asyncpg.Connection, event_type: str, data: dict[str, Any]
) -> dict[str, Any] | None:
    """Add the recipient's email at send time (it is never stored in the queue). None = there
    is nobody to email, so the event is finished without a send."""
    if event_type == "order.placed":
        details = await get_shop(conn).notification_details(data["order_id"])
        if details is None:
            return None
        items = "\n".join(
            f"- {i['name_en']} / {i['name_bn']} x {i['qty']} @ BDT {i['unit_price_bdt']}"
            for i in details["items"]
        )
        message = (
            f"New Deshi Bazar order\nOrder: {details['order_id']}\n"
            f"Name: {details['name']}\nPhone: {details['phone']}\n\n"
            f"Products:\n{items}\n\nDelivery address: {details['address']}\n"
            f"Total: BDT {details['total_bdt']}\n"
            f"Payment: {details['payment_method']} ({details['payment_status']})\n"
            f"Status: {details['status']}\n\n"
            # Telegram makes "/confirm_10252" one tappable command; "/confirm DB-10252" is not.
            f"Confirm: /confirm_{details['order_id'][3:]}\n"
            f"Reject: /reject_{details['order_id'][3:]}\n"
            "Or reply to this message with: ok / reject <reason>"
        )
        return {**details, "message": message[:3900]}
    if event_type not in ("conversation.summary", "approval.decided", "order.decided"):
        return data
    order_id = data.get("order_id")
    email = await get_shop(conn).customer_email(order_id) if order_id else None
    return {**data, "to_email": email} if email else None
