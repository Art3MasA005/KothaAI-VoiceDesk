"""/agent/v1: the tool endpoints the voice worker (and textmode) call over HTTP (PRD Section 9).

Bodies are taken raw and validated inside run_tool, so malformed input is still audited.
"""

from __future__ import annotations

import hmac
from typing import Any

import asyncpg
from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse

from backend.app.config import Settings, get_settings
from backend.app.db import get_conn
from backend.app.models.agent import CreateSessionRequest, SessionCreated
from backend.app.models.errors import ToolError
from backend.app.services.sessions import authenticate, create_session
from backend.app.services.tools import run_tool

router = APIRouter(prefix="/agent/v1", tags=["agent"])


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


async def _call(conn: asyncpg.Connection, authorization: str | None, tool: str, payload: Any):
    session = await authenticate(conn, _bearer(authorization))
    outcome = await run_tool(conn, session, tool, payload)
    return JSONResponse(outcome.body, status_code=outcome.status_code)


@router.post("/sessions", response_model=SessionCreated)
async def open_session(
    payload: Any = Body(None),
    x_agent_secret: str | None = Header(None),
    settings: Settings = Depends(get_settings),
    conn: asyncpg.Connection = Depends(get_conn),
):
    """For trusted server-side callers only (voice worker, textmode). Fails closed."""
    secret = settings.agent_shared_secret
    if not secret or not x_agent_secret or not hmac.compare_digest(secret, x_agent_secret):
        err = ToolError("UNAUTHORIZED")
        return JSONResponse(err.body().model_dump(), status_code=err.http_status)
    try:
        req = CreateSessionRequest.model_validate(payload if payload is not None else {})
    except ValueError:
        err = ToolError("INVALID_INPUT")
        return JSONResponse(err.body().model_dump(), status_code=err.http_status)
    session, token = await create_session(conn, req.channel, req.direction, req.livekit_room)
    return SessionCreated(session_id=session.id, token=token)


@router.post("/verify")
async def verify(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "verify_caller", payload)


@router.get("/order")
async def order(
    authorization: str | None = Header(None), conn: asyncpg.Connection = Depends(get_conn)
):
    return await _call(conn, authorization, "get_order_status", {})


@router.post("/actions/prepare")
async def prepare(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "prepare_action", payload)


@router.post("/actions/commit")
async def commit(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "commit_action", payload)


@router.post("/handoff")
async def handoff(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "request_human", payload)


@router.post("/otp/request")
async def otp_request(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "request_otp", payload)


@router.post("/otp/verify")
async def otp_verify(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "verify_otp", payload)


@router.post("/approvals")
async def approvals(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "request_approval", payload)


@router.post("/shop/products")
async def shop_products(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "search_products", payload)


@router.get("/shop/offers")
async def shop_offers(
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "get_offers", {})


@router.post("/kb/search")
async def kb_search(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await _call(conn, authorization, "search_knowledge", payload)
