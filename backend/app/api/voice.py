"""Voice entry points: the browser's join token and the worker's per-turn transcript posts."""

from __future__ import annotations

from typing import Any

import asyncpg
from fastapi import APIRouter, Body, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.db import get_conn
from backend.app.models.errors import ToolError
from backend.app.models.voice import TranscriptTurn, VoiceToken
from backend.app.services.chat import append_turn
from backend.app.services.limits import client_ip
from backend.app.services.sessions import authenticate
from backend.app.services.voice import VoiceNotConfigured, mint_join_token

router = APIRouter(tags=["voice"])

# A runaway worker must not fill the table: PRD S10 caps a session at 20 tool calls and calls
# at 8 minutes; 400 turns is far above any real call and still bounds the damage.
MAX_TURNS_PER_SESSION = 400


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _error(code: str) -> JSONResponse:
    err = ToolError(code)
    return JSONResponse(err.body().model_dump(), status_code=err.http_status)


@router.post("/voice/token", response_model=VoiceToken)
async def voice_token(request: Request, settings: Settings = Depends(get_settings)):
    # Each token can start a call that spends LiveKit, speech and LLM minutes (S10).
    if not request.app.state.limiters["voice_token"].allow(
        client_ip(request, settings.trust_proxy_headers)
    ):
        return _error("RATE_LIMITED")
    try:
        return mint_join_token(settings)
    except VoiceNotConfigured:
        return JSONResponse({"code": "VOICE_NOT_CONFIGURED"}, status_code=503)


@router.post("/agent/v1/transcript")
async def post_transcript(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    """One finished turn from the voice worker. Not an LLM tool: the model cannot call this."""
    session = await authenticate(conn, _bearer(authorization))
    if session is None:
        return _error("UNAUTHORIZED")
    try:
        turn = TranscriptTurn.model_validate(payload if payload is not None else {})
    except ValidationError:
        return _error("INVALID_INPUT")
    count = await conn.fetchval(
        "select count(*) from transcripts where session_id = $1", session.id
    )
    if count >= MAX_TURNS_PER_SESSION:
        return _error("INVALID_INPUT")
    await append_turn(
        conn, session.id, turn.speaker, turn.text, turn.latency.model_dump(exclude_none=True)
    )
    return {"ok": True}


@router.post("/agent/v1/sessions/end")
async def end_session(
    authorization: str | None = Header(None), conn: asyncpg.Connection = Depends(get_conn)
):
    """The worker reports the call is over; closes the session so its token stops working."""
    session = await authenticate(conn, _bearer(authorization))
    if session is None:
        return _error("UNAUTHORIZED")
    await conn.execute(
        "update call_sessions set status = 'ended', ended_at = now() where id = $1", session.id
    )
    return {"ok": True}
