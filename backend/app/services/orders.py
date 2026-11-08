"""Order lookup for the verified caller."""

from __future__ import annotations

from backend.app.adapters.base import ShopAdapter
from backend.app.models.agent import OrderItem, OrderStatus
from backend.app.models.errors import ToolError
from backend.app.services.sessions import Session


def require_verified(session: Session, level: str = "basic") -> str:
    """The session's verified order id; the only order any tool may touch (S7)."""
    if not session.verified_order_id or not session.has_level(level):
        raise ToolError("NOT_VERIFIED")
    return session.verified_order_id


async def get_order_status(shop: ShopAdapter, session: Session) -> OrderStatus:
    order = await shop.get_order(require_verified(session))
    if order is None:  # verified orders are never deleted; treat as a broken session
        raise ToolError("NOT_VERIFIED")
    return OrderStatus(
        order_id=order.id,
        status=order.status,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        total_bdt=order.total_bdt,
        items=[
            OrderItem(
                product_id=i["product_id"], name_bn=i["name_bn"], name_en=i["name_en"], qty=i["qty"]
            )
            for i in order.items
        ],
        courier_status=order.courier_status,
        address=order.address,
    )
