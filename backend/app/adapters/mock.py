"""MockShopAdapter: the Deshi Bazar demo shop, stored in our own Supabase tables."""

from __future__ import annotations

from datetime import timedelta

import asyncpg

from backend.app.adapters.base import Actor, Order, ShopAdapter

_ORDER_COLUMNS = (
    "id, status::text, payment_method, total_bdt, items, address, courier_status, locked_until"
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

    async def set_status(self, order_id: str, status: str, actor: Actor) -> Order:
        before = await self.conn.fetchval("select status::text from orders where id = $1", order_id)
        row = await self.conn.fetchrow(
            f"update orders set status = $2::order_status, updated_by = $3::actor_type "
            f"where id = $1 returning {_ORDER_COLUMNS}",
            order_id,
            status,
            actor.type,
        )
        await self._event(order_id, actor, "status_changed", {"status": before}, {"status": status})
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
