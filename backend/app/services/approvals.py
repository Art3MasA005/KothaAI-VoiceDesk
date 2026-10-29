"""Refunds and discounts as approval requests (PRD F8, S13).

The agent can only ask. This module writes an approval_requests row and nothing else: no order
field, no order event. A staff member decides on the Approvals page (M5), and only that decision
can change money.
"""

from __future__ import annotations

import asyncpg

from backend.app.adapters.base import ShopAdapter
from backend.app.models.agent import ApprovalRequest, ApprovalSubmitted
from backend.app.models.errors import ToolError
from backend.app.services.orders import require_verified
from backend.app.services.redaction import redact_text
from backend.app.services.sessions import Session


async def request_approval(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: ApprovalRequest
) -> ApprovalSubmitted:
    order_id = require_verified(session)
    order = await shop.get_order(order_id)
    if order is None:
        raise ToolError("NOT_VERIFIED")

    amount = req.amount_bdt if req.amount_bdt is not None else order.total_bdt
    if req.type == "refund":
        amount = order.total_bdt  # a full refund is the order total, whatever was asked
    if amount <= 0 or amount > order.total_bdt:
        raise ToolError("INVALID_INPUT")

    # One open request per order and type: asking again must not stack requests for staff.
    existing = await conn.fetchval(
        "select id from approval_requests "
        "where order_id = $1 and type = $2 and status = 'pending' limit 1",
        order_id,
        req.type,
    )
    if existing is not None:
        return ApprovalSubmitted(request_id=existing, status="pending", already_pending=True)

    request_id = await conn.fetchval(
        "insert into approval_requests (order_id, session_id, type, amount_bdt, reason) "
        "values ($1, $2, $3, $4, $5) returning id",
        order_id,
        session.id,
        req.type,
        amount,
        redact_text(req.reason),
    )
    return ApprovalSubmitted(request_id=request_id, status="pending")
