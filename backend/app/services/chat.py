"""Chat channel state: transcripts are the conversation history, rebuilt on every message.

Nothing lives in server memory, so any worker can serve any message and a restart loses
nothing. History is the redacted transcript; the backend adds a trusted state note (verified
order, the action awaiting a yes) so the LLM never has to remember ids itself.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg

from agent_core.brain import Conversation
from agent_core.executor import ToolResult
from backend.app.db import ConnFactory
from backend.app.services.redaction import redact_text
from backend.app.services.sessions import Session
from backend.app.services.tools import run_tool

HISTORY_TURNS = 20


LATENCY_COLUMNS = ("stt_ms", "llm_ttft_ms", "tts_ttfb_ms", "eou_ms", "v2v_ms")


async def append_turn(
    conn: asyncpg.Connection,
    session_id: UUID,
    speaker: str,
    text: str,
    latency: dict[str, int | None] | None = None,
) -> None:
    """Store one redacted turn. `latency` holds voice metrics; chat turns leave it empty."""
    values = [(latency or {}).get(col) for col in LATENCY_COLUMNS]
    async with conn.transaction():
        # Serialize turn numbering per session.
        await conn.execute("select 1 from call_sessions where id = $1 for update", session_id)
        await conn.execute(
            "insert into transcripts (session_id, turn_index, speaker, text_redacted, "
            "stt_ms, llm_ttft_ms, tts_ttfb_ms, eou_ms, v2v_ms) "
            "select $1, coalesce(max(turn_index) + 1, 0), $2, $3, $4, $5, $6, $7, $8 "
            "from transcripts where session_id = $1",
            session_id,
            speaker,
            redact_text(text),
            *values,
        )


async def load_conversation(conn: asyncpg.Connection, session: Session) -> Conversation:
    rows = await conn.fetch(
        "select speaker, text_redacted from ("
        "  select turn_index, speaker, text_redacted from transcripts where session_id = $1"
        "  order by turn_index desc limit $2"
        ") recent order by turn_index",
        session.id,
        HISTORY_TURNS,
    )
    convo = Conversation()
    for row in rows:
        if row["speaker"] == "customer":
            convo.add_customer(row["text_redacted"])
        else:
            convo.add_agent(row["text_redacted"])
    convo.state_note = await state_note(conn, session)
    return convo


async def state_note(conn: asyncpg.Connection, session: Session) -> str:
    verified = (
        f"verified order {session.verified_order_id} (level {session.verification_level})"
        if session.verified_order_id
        else "caller not verified"
    )
    pending = await conn.fetchrow(
        "select id, summary from pending_actions where session_id = $1 and committed_at is null "
        "and expires_at > now() order by created_at desc limit 1",
        session.id,
    )
    awaiting = (
        f"action {pending['id']} awaits the customer's yes: {pending['summary']}"
        if pending
        else "no action awaiting confirmation"
    )
    return f"{verified}; {awaiting}."


class InProcessExecutor:
    """Runs tools through the same run_tool as the HTTP routes, one short connection each."""

    def __init__(self, conn_factory: ConnFactory, session: Session) -> None:
        self.conn_factory = conn_factory
        self.session = session

    async def call(self, name: str, args: Any) -> ToolResult:
        async with self.conn_factory() as conn:
            outcome = await run_tool(conn, self.session, name, args)
        return ToolResult(ok=outcome.ok, body=outcome.body)


async def cancel_pending(conn: asyncpg.Connection, session: Session, action_id: UUID) -> bool:
    """The chat Cancel button: expire the action. Only ever reduces what can happen."""
    result = await conn.execute(
        "update pending_actions set expires_at = now() where id = $1 and session_id = $2 "
        "and committed_at is null and expires_at > now()",
        action_id,
        session.id,
    )
    return result.endswith(" 1")
