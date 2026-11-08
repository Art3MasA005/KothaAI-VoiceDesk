"""MockShopAdapter: the Deshi Bazar demo shop, stored in our own Supabase tables."""

from __future__ import annotations

from datetime import timedelta

import asyncpg

from backend.app.adapters.base import Actor, NewOrder, Order, ShopAdapter

_ORDER_COLUMNS = (
    "id, status::text, payment_method, total_bdt, items, address, courier_status, locked_until, "
    "payment_status"
)


def _order(row: asyncpg.Record) -> Order:
    return Order(
        id=row["id"],
        status=row["status"],
        payment_method=row["payment_method"],
        total_bdt=row["total_bdt"],
        items=row["items"],
        address=row["address"],
        courier_status=row["courier_status"],
        locked_until=row["locked_until"],
        payment_status=row["payment_status"],
    )


class MockShopAdapter(ShopAdapter):
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    async def get_order(self, order_id: str, *, for_update: bool = False) -> Order | None:
        lock = " for update" if for_update else ""
        row = await self.conn.fetchrow(
            f"select {_ORDER_COLUMNS} from orders where id = $1{lock}", order_id
        )
        return _order(row) if row else None

    async def customer_phone(self, order_id: str) -> str | None:
        return await self.conn.fetchval(
            "select c.phone from orders o join customers c on c.id = o.customer_id where o.id = $1",
            order_id,
        )

    async def customer_email(self, order_id: str) -> str | None:
        return await self.conn.fetchval(
            "select c.email from orders o join customers c on c.id = o.customer_id where o.id = $1",
            order_id,
        )

    async def notification_details(self, order_id: str) -> dict | None:
        row = await self.conn.fetchrow(
            "select o.id as order_id, c.name, c.phone, o.items, o.address, o.total_bdt, "
            "o.payment_method, o.payment_status, o.status::text "
            "from orders o join customers c on c.id = o.customer_id where o.id = $1",
            order_id,
        )
        return dict(row) if row else None

    async def set_status(self, order_id: str, status: str, actor: Actor) -> Order:
        before = await self.conn.fetchval("select status::text from orders where id = $1", order_id)
        # Only storefront orders reserved inventory at placement. Releasing it on cancellation
        # uses the current items (including earlier quantity changes), once under the order lock.
        if status == "cancelled" and before != "cancelled":
            reserved = await self.conn.fetchrow(
                "select items, checkout_key from orders where id = $1", order_id
            )
            if reserved["checkout_key"] is not None:
                for item in sorted(reserved["items"], key=lambda i: i["product_id"]):
                    await self.conn.execute(
                        "update products set stock = stock + $2 where id = $1",
                        item["product_id"],
                        item["qty"],
                    )
        row = await self.conn.fetchrow(
            f"update orders set status = $2::order_status, updated_by = $3::actor_type "
            f"where id = $1 returning {_ORDER_COLUMNS}",
            order_id,
            status,
            actor.type,
        )
        await self._event(order_id, actor, "status_changed", {"status": before}, {"status": status})
        return _order(row)

    async def item_stock(self, product_id: int, *, for_update: bool = False) -> int | None:
        lock = " for update" if for_update else ""
        return await self.conn.fetchval(
            f"select stock from products where id = $1{lock}", product_id
        )

    async def set_item_quantity(
        self, order: Order, product_id: int, qty: int, actor: Actor
    ) -> Order:
        item = next(i for i in order.items if i["product_id"] == product_id)
        delta = qty - item["qty"]
        items = [
            {**i, "qty": qty} if i["product_id"] == product_id else i
            for i in order.items
            if i["product_id"] != product_id or qty > 0
        ]
        total = order.total_bdt + delta * item["unit_price_bdt"]
        await self.conn.execute(
            "update products set stock = stock - $2 where id = $1", product_id, delta
        )
        row = await self.conn.fetchrow(
            f"update orders set items = $2, total_bdt = $3, updated_by = $4::actor_type "
            f"where id = $1 returning {_ORDER_COLUMNS}",
            order.id,
            items,
            total,
            actor.type,
        )
        await self._event(
            order.id,
            actor,
            "item_quantity_changed",
            {"items": order.items, "total_bdt": order.total_bdt},
            {"items": items, "total_bdt": total},
        )
        return _order(row)

    async def set_address(self, order_id: str, address: str, actor: Actor) -> Order:
        before = await self.conn.fetchval("select address from orders where id = $1", order_id)
        row = await self.conn.fetchrow(
            f"update orders set address = $2, updated_by = $3::actor_type "
            f"where id = $1 returning {_ORDER_COLUMNS}",
            order_id,
            address,
            actor.type,
        )
        await self._event(
            order_id, actor, "address_changed", {"address": before}, {"address": address}
        )
        return _order(row)

    async def record_failed_verification(
        self, order_id: str, *, max_failures: int, window: timedelta, lock_for: timedelta
    ) -> tuple[int, bool]:
        failures = await self.conn.fetchval(
            """
            update orders set
              verify_failures = case
                when verify_failures_at is null or verify_failures_at < now() - $2::interval
                then 1 else verify_failures + 1 end,
              verify_failures_at = case
                when verify_failures_at is null or verify_failures_at < now() - $2::interval
                then now() else verify_failures_at end
            where id = $1
            returning verify_failures
            """,
            order_id,
            window,
        )
        if failures is None or failures < max_failures:
            return failures or 0, False
        await self.conn.execute(
            "update orders set locked_until = now() + $2::interval, verify_failures = 0, "
            "verify_failures_at = null where id = $1",
            order_id,
            lock_for,
        )
        await self._event(
            order_id,
            Actor(type="system"),
            "verification_locked",
            None,
            {"locked_for": str(lock_for)},
        )
        return failures, True

    async def clear_failed_verifications(self, order_id: str) -> None:
        await self.conn.execute(
            # Only when there is something to clear: a no-op UPDATE would still bump updated_at and
            # make the admin panel's live view show an order "changed" by a mere verification.
            "update orders set verify_failures = 0, verify_failures_at = null "
            "where id = $1 and (verify_failures <> 0 or verify_failures_at is not null)",
            order_id,
        )

    async def create_order(self, new: NewOrder) -> Order:
        row = await self.conn.fetchrow(
            "insert into orders (id, customer_id, items, total_bdt, payment_method, "
            "payment_status, status, address, courier_status, updated_by, checkout_key) "
            "values ('DB-' || nextval('order_number_seq'), $1, $2, $3, $4, $5, $6::order_status, "
            "$7, 'not_dispatched', 'system', $8) "
            f"returning {_ORDER_COLUMNS}",
            new.customer_id,
            new.items,
            new.total_bdt,
            new.payment_method,
            new.payment_status,
            new.status,
            new.address,
            new.checkout_key,
        )
        order = _order(row)
        await self._event(order.id, Actor("system"), "order_placed", None, {"status": new.status})
        return order

    async def record_approval_decision(
        self, order_id: str, kind: str, amount_bdt: int | None, status: str, actor: Actor
    ) -> None:
        # The mock shop has no payments, so nothing on the order changes: the event is the record.
        await self._event(
            order_id,
            actor,
            f"{kind}_{status}",
            {"approval": "pending"},
            {"approval": status, "amount_bdt": amount_bdt},
        )

    async def _event(
        self, order_id: str, actor: Actor, event: str, before: dict | None, after: dict | None
    ) -> None:
        await self.conn.execute(
            "insert into order_events (order_id, actor_type, actor_id, session_id, event, "
            "before, after) values ($1, $2::actor_type, $3, $4, $5, $6, $7)",
            order_id,
            actor.type,
            actor.id,
            actor.session_id,
            event,
            before,
            after,
        )
