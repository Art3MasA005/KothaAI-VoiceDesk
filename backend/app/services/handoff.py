"""Human handoff (F4). The ticket and its Telegram alert are queued together; the AI summary is
added to the ticket when the conversation ends (services/postprocess.py)."""

from __future__ import annotations

import asyncpg

from backend.app.models.agent import HandoffRequest, HandoffResult
from backend.app.services.events import enqueue
from backend.app.services.redaction import redact_text
from backend.app.services.sessions import Session


async def request_human(
    conn: asyncpg.Connection, session: Session, req: HandoffRequest
) -> HandoffResult:
    existing = await conn.fetchval(
        "select id from tickets where session_id = $1 and status = 'open' order by id limit 1",
        session.id,
    )
    if existing is not None:
        return HandoffResult(ticket_id=existing, already_open=True)
    reason = redact_text(req.reason)
    ticket_id = await conn.fetchval(
        "insert into tickets (session_id, order_id, reason, summary) "
        "values ($1, $2, $3, $4) returning id",
        session.id,
        session.verified_order_id,
        reason,
        reason,
    )
    # Alert now, not when the chat ends: a person is needed while the customer may still wait.
    await enqueue(
        conn,
        "handoff.created",
        f"ticket:{ticket_id}",
        {
            "ticket_id": ticket_id,
            "reason": reason,
            "order_id": session.verified_order_id,
            "channel": session.channel,
            "session_id": str(session.id),
        },
    )
    return HandoffResult(ticket_id=ticket_id)
