"""Refunds and discounts as approval requests (PRD F8, S13).

The agent can only ask: request_approval writes an approval_requests row and nothing else, no
order field and no order event. An admin decides on the Approvals page (decide), and only that
decision reaches the shop, as an order_events row with actor admin, plus an email to the customer.
"""

from __future__ import annotations

from uuid import UUID

import asyncpg

from backend.app.adapters.base import Actor, ShopAdapter
from backend.app.models.admin import ApprovalDecided, ApprovalDecisionRequest, StaffUser
from backend.app.models.agent import ApprovalRequest, ApprovalSubmitted
from backend.app.models.errors import ToolError
from backend.app.services.events import enqueue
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


async def decide(
    conn: asyncpg.Connection,
    shop: ShopAdapter,
    staff: StaffUser,
    request_id: UUID,
    req: ApprovalDecisionRequest,
) -> ApprovalDecided:
    if staff.role != "admin":  # S13: viewers can look, never decide
        raise ToolError("STAFF_FORBIDDEN")
    status = "approved" if req.decision == "approve" else "rejected"
    async with conn.transaction():
        # Row lock: two admins pressing at once get one decision and one "already decided".
        row = await conn.fetchrow(
            "select order_id, type, amount_bdt, status from approval_requests "
            "where id = $1 for update",
            request_id,
        )
        if row is None:
            raise ToolError("APPROVAL_NOT_FOUND")
        if row["status"] != "pending":
            raise ToolError("APPROVAL_ALREADY_DECIDED")
        decided_at = await conn.fetchval(
            "update approval_requests set status = $2, decided_by = $3, decided_at = now() "
            "where id = $1 returning decided_at",
            request_id,
            status,
            staff.id,
        )
        await shop.record_approval_decision(
            row["order_id"], row["type"], row["amount_bdt"], status, Actor("admin", str(staff.id))
        )
        # The customer hears the outcome by email (F8); the address is looked up at send time.
        await enqueue(
            conn,
            "approval.decided",
            f"approval:{request_id}",
            {
                "request_id": str(request_id),
                "order_id": row["order_id"],
                "type": row["type"],
                "amount_bdt": row["amount_bdt"],
                "status": status,
            },
        )
    return ApprovalDecided(
        request_id=request_id, order_id=row["order_id"], status=status, decided_at=decided_at
    )
