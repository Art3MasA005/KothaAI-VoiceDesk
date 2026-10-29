"""Audit log writer (S9). tool_calls is append-only; this module only ever inserts."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg

from backend.app.services.redaction import redact_args


async def record_tool_call(
    conn: asyncpg.Connection,
    *,
    session_id: UUID | None,
    tool: str,
    args: Any,
    result_status: str,
    verification_level: str | None,
    latency_ms: int,
    result_summary: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        "insert into tool_calls (session_id, tool, args_redacted, result_status, "
        "verification_level, latency_ms, result_summary) "
        "values ($1, $2, $3, $4, $5::verification_level, $6, $7)",
        session_id,
        tool,
        redact_args(args),
        result_status,
        verification_level,
        latency_ms,
        result_summary,
    )
