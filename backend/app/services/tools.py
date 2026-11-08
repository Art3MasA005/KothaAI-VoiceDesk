"""The one entry point for every agent tool, used by the HTTP routes and the in-process chat.

run_tool validates input, runs the service in a transaction under a lock on the session row,
and writes the audit row before returning, for successes and failures alike (S1, S9).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import asyncpg
from pydantic import BaseModel, ValidationError

from backend.app.adapters.base import ShopAdapter
from backend.app.adapters.mock import MockShopAdapter
from backend.app.models.agent import (
    ApprovalRequest,
    CommitRequest,
    EmptyRequest,
    HandoffRequest,
    KbSearchRequest,
    OtpVerifyRequest,
    PrepareRequest,
    ProductSearchRequest,
    VerifyRequest,
)
from backend.app.models.errors import ToolError
from backend.app.services import (
    actions,
    approvals,
    handoff,
    kb,
    orders,
    otp,
    shop_info,
    verification,
)
from backend.app.services.audit import record_tool_call
from backend.app.services.limits import enforce_session_limits
from backend.app.services.sessions import Session, current_level, lock_session

Handler = Callable[[asyncpg.Connection, ShopAdapter, Session, Any], Awaitable[BaseModel]]


@dataclass(frozen=True)
class ToolSpec:
    request: type[BaseModel]
    handler: Handler
    # Result fields safe to keep in the audit log (no customer data: viewers can read it).
    summary: tuple[str, ...] = ()


TOOLS: dict[str, ToolSpec] = {
    "verify_caller": ToolSpec(
        VerifyRequest, verification.verify_caller, ("verified", "attempts_left", "locked")
    ),
    "search_knowledge": ToolSpec(KbSearchRequest, kb.search_knowledge, ("confident", "doc_ids")),
    "get_order_status": ToolSpec(
        EmptyRequest, lambda conn, shop, session, req: orders.get_order_status(shop, session)
    ),
    "prepare_action": ToolSpec(PrepareRequest, actions.prepare_action, ("action_type",)),
    "commit_action": ToolSpec(
        CommitRequest, actions.commit_action, ("action_type", "order_status", "replayed")
    ),
    "request_otp": ToolSpec(EmptyRequest, otp.request_otp),
    "verify_otp": ToolSpec(OtpVerifyRequest, otp.verify_otp),
    "request_approval": ToolSpec(ApprovalRequest, approvals.request_approval),
    "search_products": ToolSpec(
        ProductSearchRequest, shop_info.search_products, ("total_matches",)
    ),
    "get_offers": ToolSpec(
        EmptyRequest,
        lambda conn, shop, session, req: shop_info.get_offers(conn, shop, session),
        ("offer_count",),
    ),
    "request_human": ToolSpec(
        HandoffRequest, lambda conn, shop, session, req: handoff.request_human(conn, session, req)
    ),
}


@dataclass(frozen=True)
class ToolOutcome:
    ok: bool
    status_code: int
    body: dict[str, Any]

    @property
    def code(self) -> str:
        return "ok" if self.ok else self.body["code"]


def get_shop(conn: asyncpg.Connection) -> ShopAdapter:
    return MockShopAdapter(conn)


async def run_tool(
    conn: asyncpg.Connection, session: Session | None, name: str, raw_args: Any
) -> ToolOutcome:
    started = time.perf_counter()
    try:
        outcome = await _execute(conn, session, name, raw_args)
    except ToolError as err:
        outcome = ToolOutcome(False, err.http_status, err.body().model_dump())
    except Exception:
        await _audit(conn, session, name, raw_args, "INTERNAL_ERROR", started)
        raise
    spec = TOOLS.get(name)
    summary = (
        {k: outcome.body[k] for k in spec.summary if k in outcome.body}
        if outcome.ok and spec and spec.summary
        else None
    )
    await _audit(conn, session, name, raw_args, outcome.code, started, summary)
    return outcome


async def _audit(
    conn: asyncpg.Connection,
    session: Session | None,
    name: str,
    raw_args: Any,
    status: str,
    started: float,
    summary: dict[str, Any] | None = None,
) -> None:
    await record_tool_call(
        conn,
        session_id=session.id if session else None,
        tool=name,
        args=raw_args,
        result_status=status,
        verification_level=await current_level(conn, session.id) if session else None,
        latency_ms=round((time.perf_counter() - started) * 1000),
        result_summary=summary,
    )


async def _execute(
    conn: asyncpg.Connection, session: Session | None, name: str, raw_args: Any
) -> ToolOutcome:
    if session is None:
        raise ToolError("UNAUTHORIZED")
    spec = TOOLS.get(name)
    if spec is None:  # the allowlist (S1)
        raise ToolError("INVALID_INPUT")
    try:
        req = spec.request.model_validate(raw_args if raw_args is not None else {})
    except ValidationError as exc:
        raise ToolError("INVALID_INPUT") from exc

    async with conn.transaction():
        fresh = await lock_session(conn, session.id)
        if fresh is None:
            raise ToolError("UNAUTHORIZED")
        await enforce_session_limits(conn, fresh)
        result = await spec.handler(conn, get_shop(conn), fresh, req)
    return ToolOutcome(True, 200, result.model_dump(mode="json"))
