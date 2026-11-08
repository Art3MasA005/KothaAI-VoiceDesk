"""Two-step commit for every order change (S4) with idempotent commits (S5).

prepare_action validates the change and stores it with a read-back summary; nothing changes yet.
commit_action applies it only if it was prepared in this session, has not expired, and is still
valid for the order's current state. Committing the same action twice returns the first result.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg
from pydantic import ValidationError

from backend.app.adapters.base import Actor, Order, ShopAdapter
from backend.app.models.agent import (
    AddressParams,
    CommitRequest,
    CommitResult,
    ItemQuantityParams,
    PreparedAction,
    PrepareRequest,
    ReasonParams,
)
from backend.app.models.errors import ToolError
from backend.app.services.orders import require_verified
from backend.app.services.sessions import Session

ACTION_TTL = timedelta(minutes=5)

# Action type -> (verification level needed, params schema).
ACTIONS = {
    "confirm_cod": ("basic", ReasonParams),
    "cancel_order": ("basic", ReasonParams),
    "change_address": ("otp", AddressParams),
    "change_item_quantity": ("basic", ItemQuantityParams),
}
# Never agent actions (S13, CLAUDE.md rule 12); they go through request_approval (M3).
APPROVAL_TYPES = frozenset({"refund", "partial_refund", "discount", "price_change"})
CHANGEABLE = frozenset({"pending_cod", "confirmed", "packed"})


def _check_state(action_type: str, order: Order) -> None:
    if order.status == "cancelled":
        raise ToolError("ORDER_ALREADY_CANCELLED")
    if action_type == "confirm_cod" and order.status != "pending_cod":
        raise ToolError("ORDER_NOT_PENDING_COD")
    if order.status not in CHANGEABLE:
        raise ToolError("ORDER_ALREADY_SHIPPED")


def _summaries(action_type: str, order: Order, params: dict) -> tuple[str, str]:
    total = f"{order.total_bdt:,}"
    if action_type == "change_item_quantity":
        item = next(i for i in order.items if i["product_id"] == params["product_id"])
        qty = params["qty"]
        new_total = order.total_bdt + (qty - item["qty"]) * item["unit_price_bdt"]
        return (
            f"অর্ডার {order.id}: {item['name_bn']} {item['qty']} থেকে {qty}টি হবে। "
            f"ডেলিভারিসহ নতুন মোট {new_total:,} টাকা।",
            f"Order {order.id}: {item['name_en']} changes from {item['qty']} to {qty}. "
            f"New total including delivery: {new_total:,} taka.",
        )
    if action_type == "confirm_cod":
        return (
            f"অর্ডার {order.id}, মোট {total} টাকা, ক্যাশ অন ডেলিভারিতে কনফার্ম করা হবে।",
            f"Order {order.id}, total {total} taka, will be confirmed for cash on delivery.",
        )
    if action_type == "cancel_order":
        return (
            f"অর্ডার {order.id}, মোট {total} টাকা, ক্যান্সেল করা হবে।",
            f"Order {order.id}, total {total} taka, will be cancelled.",
        )
    address = params["address"]
    return (
        f"অর্ডার {order.id}-এর ডেলিভারি ঠিকানা বদলে হবে: {address}",
        f"The delivery address for order {order.id} will change to: {address}",
    )


async def prepare_action(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: PrepareRequest
) -> PreparedAction:
    order_id = require_verified(session)
    if req.type in APPROVAL_TYPES:
        raise ToolError("APPROVAL_REQUIRED")
    if req.type not in ACTIONS:
        raise ToolError("INVALID_INPUT")
    level, schema = ACTIONS[req.type]
    if not session.has_level(level):
        raise ToolError("OTP_REQUIRED" if level == "otp" else "NOT_VERIFIED")
    try:
        params = schema.model_validate(req.params).model_dump(exclude_none=True)
    except ValidationError as exc:
        raise ToolError("INVALID_INPUT") from exc

    order = await shop.get_order(order_id)
    if order is None:
        raise ToolError("NOT_VERIFIED")
    _check_state(req.type, order)
    if req.type == "change_item_quantity":
        await _check_item(shop, order, params)
    summary_bn, summary_en = _summaries(req.type, order, params)

    # A new proposal replaces any earlier open one, so a "yes" can only confirm the latest
    # read-back.
    await conn.execute(
        "update pending_actions set expires_at = now() "
        "where session_id = $1 and committed_at is null and expires_at > now()",
        session.id,
    )
    # The latest transcript row now; commit needs a customer turn after it (see commit_action).
    last_turn = await conn.fetchval(
        "select coalesce(max(id), 0) from transcripts where session_id = $1", session.id
    )
    row = await conn.fetchrow(
        "insert into pending_actions (session_id, order_id, action_type, payload, summary, "
        "expires_at) values ($1, $2, $3, $4, $5, now() + $6::interval) returning id, expires_at",
        session.id,
        order_id,
        req.type,
        {
            "params": params,
            "summary_en": summary_en,
            "items_before": order.items,
            "total_before": order.total_bdt,
            "after_turn": last_turn,
        },
        summary_bn,
        ACTION_TTL,
    )
    return PreparedAction(
        action_id=row["id"],
        action_type=req.type,
        summary_bn=summary_bn,
        summary_en=summary_en,
        expires_at=row["expires_at"],
    )


async def commit_action(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: CommitRequest
) -> CommitResult:
    require_verified(session)
    row = await conn.fetchrow(
        "select id, order_id, action_type, payload, expires_at, committed_at, result "
        "from pending_actions where id = $1 and session_id = $2 for update",
        req.action_id,
        session.id,
    )
    # Another session's action looks exactly like a missing one.
    if row is None or row["order_id"] != session.verified_order_id:
        raise ToolError("ACTION_NOT_FOUND")
    if row["committed_at"] is not None:
        return CommitResult(**row["result"], replayed=True)
    if row["expires_at"] <= datetime.now(UTC):
        raise ToolError("ACTION_EXPIRED")
    if session.channel == "chat" and not await _customer_spoke_since(
        conn, session.id, row["payload"].get("after_turn")
    ):
        raise ToolError("READBACK_REQUIRED")

    action_type = row["action_type"]
    level, _schema = ACTIONS[action_type]
    if not session.has_level(level):
        raise ToolError("OTP_REQUIRED" if level == "otp" else "NOT_VERIFIED")

    # Re-check against the order as it is now: an admin may have changed it since prepare.
    order = await shop.get_order(row["order_id"], for_update=True)
    if order is None:
        raise ToolError("ACTION_NOT_FOUND")
    _check_state(action_type, order)

    actor = Actor(type="agent", id=f"session:{session.id}", session_id=session.id)
    params = row["payload"]["params"]
    if action_type == "change_item_quantity":
        if (
            order.items != row["payload"]["items_before"]
            or order.total_bdt != row["payload"]["total_before"]
        ):
            raise ToolError("ACTION_STALE")
        await _check_item(shop, order, params, for_update=True)
        order = await shop.set_item_quantity(order, params["product_id"], params["qty"], actor)
    elif action_type == "confirm_cod":
        order = await shop.set_status(order.id, "confirmed", actor)
    elif action_type == "cancel_order":
        order = await shop.set_status(order.id, "cancelled", actor)
    else:
        order = await shop.set_address(order.id, params["address"], actor)

    result = CommitResult(
        action_id=row["id"], action_type=action_type, order_id=order.id, order_status=order.status
    )
    await conn.execute(
        "update pending_actions set committed_at = now(), idempotency_key = $2, result = $3 "
        "where id = $1",
        row["id"],
        _idempotency_key(row["id"]),
        result.model_dump(mode="json", exclude={"replayed"}),
    )
    return result


async def _check_item(
    shop: ShopAdapter, order: Order, params: dict, *, for_update: bool = False
) -> None:
    if order.payment_method != "cod" or order.payment_status != "unpaid":
        raise ToolError("APPROVAL_REQUIRED")
    item = next((i for i in order.items if i["product_id"] == params["product_id"]), None)
    if item is None or item["qty"] == params["qty"]:
        raise ToolError("INVALID_INPUT")
    if params["qty"] == 0 and len(order.items) == 1:
        raise ToolError("LAST_ITEM")
    stock = await shop.item_stock(params["product_id"], for_update=for_update)
    if stock is None or stock < params["qty"] - item["qty"]:
        raise ToolError("OUT_OF_STOCK")


async def _customer_spoke_since(
    conn: asyncpg.Connection, session_id: UUID, after_turn: int | None
) -> bool:
    """Rule 2: the customer's yes must come after the read-back. A model that prepares and
    commits in one turn (seen in the 2026-11-08 scenario run) is refused here, whatever the
    prompt says. Chat only: chat stores the customer turn before the model runs, while the
    voice worker posts transcripts asynchronously, so voice would race (docs/decisions.md)."""
    if after_turn is None:  # prepared before this check existed; its TTL is short
        return True
    return await conn.fetchval(
        "select exists (select 1 from transcripts where session_id = $1 "
        "and speaker = 'customer' and id > $2)",
        session_id,
        after_turn,
    )


def _idempotency_key(action_id: UUID) -> str:
    # One commit per prepared action: the unique key makes a second apply impossible even if
    # the row lock were bypassed.
    return f"commit:{action_id}"
