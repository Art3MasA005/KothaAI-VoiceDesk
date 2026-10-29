"""/chat: the website chat channel (F9). Replies stream as Server-Sent Events.

Runs the shared agent_core brain with tools in-process; same prompts, tools and authorization
as voice. The session token lives only in an HttpOnly cookie (S14).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from agent_core.brain import (
    FALLBACK_BN,
    Brain,
    ConfirmCard,
    Done,
    Text,
    ToolFinished,
    ToolStarted,
)
from agent_core.llm import LLM, LLMConfig, OpenRouterLLM
from agent_core.prompts import GREETING_BN, GREETING_EN
from backend.app.config import Settings, get_settings
from backend.app.db import ConnFactory, get_conn, get_conn_factory
from backend.app.models.errors import ToolError
from backend.app.services.chat import (
    InProcessExecutor,
    append_turn,
    cancel_pending,
    load_conversation,
)
from backend.app.services.limits import MAX_CHAT_MESSAGES, chat_messages_used, client_ip
from backend.app.services.output import sanitize_agent_text
from backend.app.services.sessions import Session, authenticate, create_session, end_session
from backend.app.services.tools import run_tool

router = APIRouter(prefix="/chat", tags=["chat"])

COOKIE = "kb_chat"
COOKIE_MAX_AGE = 2 * 60 * 60


class ChatMessage(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=1, max_length=500)  # S14


def get_llm(settings: Settings = Depends(get_settings)) -> LLM:
    return OpenRouterLLM(
        LLMConfig(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key,
            model=settings.llm_model,
            reasoning=settings.llm_reasoning,
        )
    )


def _error(code: str) -> JSONResponse:
    err = ToolError(code)
    return JSONResponse(err.body().model_dump(), status_code=err.http_status)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _chat_session(conn: asyncpg.Connection, request: Request) -> Session | None:
    session = await authenticate(conn, request.cookies.get(COOKIE))
    return session if session and session.channel == "chat" else None


@router.post("/sessions")
async def open_chat(
    request: Request,
    settings: Settings = Depends(get_settings),
    conn: asyncpg.Connection = Depends(get_conn),
):
    ip = client_ip(request, settings.trust_proxy_headers)
    if not request.app.state.limiters["chat_session"].allow(ip):
        return _error("RATE_LIMITED")
    session, token = await create_session(conn, "chat")
    await append_turn(conn, session.id, "agent", GREETING_BN)
    response = JSONResponse({"greeting_bn": GREETING_BN, "greeting_en": GREETING_EN})
    response.set_cookie(
        COOKIE,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        secure=settings.chat_cookie_secure,
        samesite="lax",
        path="/chat",
    )
    return response


@router.post("/end")
async def end_chat(request: Request, conn: asyncpg.Connection = Depends(get_conn)):
    """The visitor closed the chat; the summary is written in the background."""
    session = await _chat_session(conn, request)
    if session is None:
        return _error("UNAUTHORIZED")
    await end_session(conn, session.id)
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/chat")
    return response


@router.post("/messages")
async def send_message(
    request: Request,
    payload: Any = Body(None),
    conn_factory: ConnFactory = Depends(get_conn_factory),
    llm: LLM = Depends(get_llm),
    settings: Settings = Depends(get_settings),
):
    async with conn_factory() as conn:
        session = await _chat_session(conn, request)
        if session is None:
            return _error("UNAUTHORIZED")
        ip = client_ip(request, settings.trust_proxy_headers)
        if not request.app.state.limiters["chat_message"].allow(f"{ip}|{session.id}"):
            return _error("RATE_LIMITED")
        if await chat_messages_used(conn, session) >= MAX_CHAT_MESSAGES:
            return _error("SESSION_LIMIT")
        try:
            message = ChatMessage.model_validate(payload if payload is not None else {})
        except ValidationError:
            return _error("INVALID_INPUT")
        convo = await load_conversation(conn, session)
        await append_turn(conn, session.id, "customer", message.text)

    brain = Brain(llm, InProcessExecutor(conn_factory, session))

    async def events() -> AsyncIterator[str]:
        reply = FALLBACK_BN
        try:
            async for event in brain.turn(convo, message.text):
                if isinstance(event, Text):
                    yield _sse("token", {"text": event.text})
                elif isinstance(event, ToolStarted):
                    yield _sse(
                        "tool", {"name": event.name, "status": "started", "filler": event.filler}
                    )
                elif isinstance(event, ToolFinished):
                    yield _sse("tool", {"name": event.name, "status": event.code})
                elif isinstance(event, ConfirmCard):
                    yield _sse(
                        "confirm",
                        {
                            "action_id": event.action_id,
                            "summary_bn": event.summary_bn,
                            "summary_en": event.summary_en,
                        },
                    )
                elif isinstance(event, Done):
                    reply = event.text
        except Exception:
            # The LLM or network failed mid-turn; tell the customer instead of hanging.
            yield _sse("error", {"code": "LLM_UNAVAILABLE", "say_bn": FALLBACK_BN})
            reply = FALLBACK_BN
        reply = sanitize_agent_text(reply, settings.shop_domain)
        async with conn_factory() as conn:
            await append_turn(conn, session.id, "agent", reply)
        yield _sse("done", {"text": reply})

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/actions/{action_id}/confirm")
async def confirm_action(
    action_id: UUID, request: Request, conn: asyncpg.Connection = Depends(get_conn)
):
    """The Confirm button counts as the customer's yes; the backend still requires the
    prepared, unexpired, same-session action (F9, S4)."""
    session = await _chat_session(conn, request)
    if session is None:
        return _error("UNAUTHORIZED")
    await append_turn(conn, session.id, "customer", "[Confirm button]")
    outcome = await run_tool(conn, session, "commit_action", {"action_id": str(action_id)})
    reply = "হয়ে গেছে, পরিবর্তনটা সম্পন্ন হয়েছে।" if outcome.ok else outcome.body["say_bn"]
    await append_turn(conn, session.id, "agent", reply)
    return JSONResponse({**outcome.body, "reply_bn": reply}, status_code=outcome.status_code)


@router.post("/actions/{action_id}/cancel")
async def cancel_action(
    action_id: UUID, request: Request, conn: asyncpg.Connection = Depends(get_conn)
):
    session = await _chat_session(conn, request)
    if session is None:
        return _error("UNAUTHORIZED")
    cancelled = await cancel_pending(conn, session, action_id)
    await append_turn(conn, session.id, "customer", "[Cancel button]")
    reply = "ঠিক আছে, কিছুই বদলানো হয়নি। কী ঠিক করতে চান বলুন?"
    await append_turn(conn, session.id, "agent", reply)
    return JSONResponse({"cancelled": cancelled, "reply_bn": reply})
