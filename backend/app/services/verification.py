"""Caller verification (S2) and the failed-attempt lockout (S10)."""

from __future__ import annotations

import hmac
from datetime import UTC, datetime, timedelta

import asyncpg

from backend.app.adapters.base import ShopAdapter
from backend.app.models.agent import VerifyRequest, VerifyResult
from backend.app.models.errors import ToolError
from backend.app.services.sessions import Session

MAX_FAILURES = 3
FAILURE_WINDOW = timedelta(minutes=15)
LOCK_FOR = timedelta(minutes=15)


async def verify_caller(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: VerifyRequest
) -> VerifyResult:
    if session.verified_order_id:
        # One verified order per session (S7); re-verifying the same one is harmless.
        if session.verified_order_id == req.order_id:
            return VerifyResult(verified=True, attempts_left=MAX_FAILURES)
        raise ToolError("ALREADY_VERIFIED")

    # Per-session cap: stops probing many order ids, which the per-order lock alone would not.
    if session.verify_attempts >= MAX_FAILURES:
        raise ToolError("VERIFY_ATTEMPTS_EXCEEDED")

    order = await shop.get_order(req.order_id, for_update=True)
    if order and order.locked_until and order.locked_until > datetime.now(UTC):
        raise ToolError("ORDER_LOCKED")

    phone = await shop.customer_phone(req.order_id) if order else None
    # A missing order and a wrong phone look the same to the caller: no order enumeration.
    matched = phone is not None and hmac.compare_digest(phone[-4:], req.phone_last4)

    if matched:
        await shop.clear_failed_verifications(req.order_id)
        await conn.execute(
            "update call_sessions set verified_order_id = $2, verification_level = 'basic' "
            "where id = $1",
            session.id,
            req.order_id,
        )
        return VerifyResult(verified=True, attempts_left=MAX_FAILURES)

    session_failures = session.verify_attempts + 1
    await conn.execute(
        "update call_sessions set verify_attempts = $2 where id = $1", session.id, session_failures
    )
    order_failures, locked = 0, False
    if order:
        order_failures, locked = await shop.record_failed_verification(
            req.order_id, max_failures=MAX_FAILURES, window=FAILURE_WINDOW, lock_for=LOCK_FOR
        )
    left = 0 if locked else max(0, MAX_FAILURES - max(session_failures, order_failures))
    return VerifyResult(verified=False, attempts_left=left, locked=locked)
