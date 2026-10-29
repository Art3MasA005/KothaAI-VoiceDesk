"""Conversation sessions and their bearer tokens.

Verification state lives here, in the backend, never in the LLM context (S2). Only a hash of
the token is stored, so a database leak does not hand out live sessions.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import asyncpg

LEVELS = ("none", "basic", "otp")


@dataclass(frozen=True)
class Session:
    id: UUID
    channel: str
    status: str
    verified_order_id: str | None
    verification_level: str
    verify_attempts: int
    started_at: datetime

    def has_level(self, required: str) -> bool:
        return LEVELS.index(self.verification_level) >= LEVELS.index(required)


_COLUMNS = (
    "id, channel::text, status, verified_order_id, verification_level::text, verify_attempts, "
    "started_at"
)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _session(row: asyncpg.Record) -> Session:
    return Session(
        id=row["id"],
        channel=row["channel"],
        status=row["status"],
        verified_order_id=row["verified_order_id"],
        verification_level=row["verification_level"],
        verify_attempts=row["verify_attempts"],
        started_at=row["started_at"],
    )


async def create_session(
    conn: asyncpg.Connection,
    channel: str,
    direction: str = "inbound",
    livekit_room: str | None = None,
) -> tuple[Session, str]:
    token = secrets.token_urlsafe(32)
    row = await conn.fetchrow(
        f"insert into call_sessions (channel, direction, livekit_room, token_hash) "
        f"values ($1::channel_type, $2, $3, $4) returning {_COLUMNS}",
        channel,
        direction,
        livekit_room,
        hash_token(token),
    )
    return _session(row), token


async def authenticate(conn: asyncpg.Connection, token: str | None) -> Session | None:
    """The active session this token belongs to, or None."""
    if not token:
        return None
    row = await conn.fetchrow(
        f"select {_COLUMNS} from call_sessions where token_hash = $1 and status = 'active'",
        hash_token(token),
    )
    return _session(row) if row else None


async def lock_session(conn: asyncpg.Connection, session_id: UUID) -> Session | None:
    """Re-read the session under a row lock, so one session's tool calls run one at a time."""
    row = await conn.fetchrow(
        f"select {_COLUMNS} from call_sessions where id = $1 and status = 'active' for update",
        session_id,
    )
    return _session(row) if row else None


async def end_session(conn: asyncpg.Connection, session_id: UUID) -> None:
    """Close a session so its token stops working; the background loop then summarizes it."""
    await conn.execute(
        "update call_sessions set status = 'ended', ended_at = now() "
        "where id = $1 and status = 'active'",
        session_id,
    )


async def current_level(conn: asyncpg.Connection, session_id: UUID) -> str | None:
    return await conn.fetchval(
        "select verification_level::text from call_sessions where id = $1", session_id
    )
