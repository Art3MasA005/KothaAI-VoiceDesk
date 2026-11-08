"""The owner confirms or rejects a pending COD order; the customer is told by email.

Called only from the authenticated owner channel (owner_commands), never by the customer
agent. The status change goes through the ShopAdapter so it writes an order_events row with
the owner as an admin actor (rule 11); rejecting releases reserved stock through the same
adapter path as any cancellation. The email is queued in the same transaction (rule 17).
"""

from __future__ import annotations

from typing import Literal

import asyncpg

from agent_core.redaction import redact_text
from backend.app.adapters.base import Actor
from backend.app.services.events import enqueue
from backend.app.services.tools import get_shop

Decision = Literal["confirmed", "rejected"]
STATUS: dict[Decision, str] = {"confirmed": "confirmed", "rejected": "cancelled"}


class DecisionError(Exception):
    """A refusal the owner sees as a Telegram reply; nothing was changed."""


async def decide(
    conn: asyncpg.Connection,
    order_id: str,
    decision: Decision,
    actor_id: str,
    reason: str | None = None,
) -> tuple[str, bool]:
    """Returns (reply text, changed). Repeating the same decision changes nothing."""
    shop = get_shop(conn)
    order = await shop.get_order(order_id, for_update=True)
    if order is None:
        raise DecisionError(f"{order_id}: অর্ডারটি পাওয়া যায়নি।")
    target = STATUS[decision]
    if order.status == target:
        return f"{order_id} আগেই {_word(decision)} করা আছে; কিছু বদলায়নি।", False
    if order.status != "pending_cod" or order.payment_method != "cod":
        # Paid orders are confirmed at checkout; rejecting one would mean a refund, which
        # stays an approval decision in the admin panel (rule 12).
        raise DecisionError(
            f"{order_id} এখন '{order.status}'। শুধু pending COD অর্ডার confirm বা reject করা যায়।"
        )
    actor = Actor(type="admin", id=actor_id)
    order = await shop.set_status(order_id, target, actor)
    await enqueue(
        conn,
        "order.decided",
        f"{order_id}:{decision}",
        {
            "order_id": order_id,
            "decision": decision,
            "total_bdt": order.total_bdt,
            # Owner-written, but still redacted before it is stored or emailed (rule 4).
            "reason": redact_text(reason.strip())[:200] if reason and reason.strip() else None,
        },
    )
    return (
        f"{order_id} {_word(decision)} করা হয়েছে। Customer-কে email পাঠানোর জন্য queue-তে রাখা হলো।",
        True,
    )


def _word(decision: Decision) -> str:
    return "confirm" if decision == "confirmed" else "reject (বাতিল)"
