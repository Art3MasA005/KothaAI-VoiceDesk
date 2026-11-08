"""Abuse and cost guards (PRD S10, S14).

Session caps live in the database (they must hold across workers and restarts). Request-rate
limits are in memory per process: the backend runs as a single instance (Render free tier), and
they only need to slow a script down, not survive a restart.
"""

from __future__ import annotations

import time
from collections import deque
from datetime import UTC, datetime, timedelta

import asyncpg
from fastapi import Request

from backend.app.models.errors import ToolError
from backend.app.services.sessions import Session

MAX_TOOL_CALLS_PER_SESSION = 20
MAX_CALL = timedelta(minutes=8)
# The worker says goodbye just before 8 minutes; this covers its last tool call and clock skew.
CALL_GRACE = timedelta(seconds=30)
MAX_CHAT_MESSAGES = 40


class RateLimiter:
    """Sliding-window limit: at most `limit` hits per `window` seconds for each key.
    `limit=None` allows everything (local testing, RATE_LIMITS=false)."""

    def __init__(self, limit: int | None, window: float, clock=time.monotonic) -> None:
        self.limit, self.window, self.clock = limit, window, clock
        self.hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        if self.limit is None:
            return True
        now = self.clock()
        hits = self.hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


def default_limiters(enabled: bool = True) -> dict[str, RateLimiter]:
    def limit(n: int) -> int | None:
        return n if enabled else None

    return {
        # Each voice token can start a call that spends LiveKit, STT and LLM minutes.
        "voice_token": RateLimiter(limit=limit(5), window=600),
        "chat_session": RateLimiter(limit=limit(10), window=600),
        "chat_message": RateLimiter(limit=limit(20), window=60),
        # Per shop account: every order holds stock until someone cancels it.
        "checkout": RateLimiter(limit=limit(10), window=600),
    }


def client_ip(request: Request, trust_proxy: bool) -> str:
    """The caller's IP. Behind Render's proxy the real address is the first X-Forwarded-For
    entry; that header is only trusted when configured, since a client can forge it."""
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


async def enforce_session_limits(conn: asyncpg.Connection, session: Session) -> None:
    """Raise SESSION_LIMIT if this session may not make another tool call."""
    if (
        session.channel == "voice"
        and datetime.now(UTC) - session.started_at > MAX_CALL + CALL_GRACE
    ):
        raise ToolError("SESSION_LIMIT")
    calls = await conn.fetchval("select count(*) from tool_calls where session_id = $1", session.id)
    if calls >= MAX_TOOL_CALLS_PER_SESSION:
        raise ToolError("SESSION_LIMIT")


async def chat_messages_used(conn: asyncpg.Connection, session: Session) -> int:
    return await conn.fetchval(
        "select count(*) from transcripts where session_id = $1 and speaker = 'customer'",
        session.id,
    )
