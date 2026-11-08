"""Storefront: shop accounts, checkout and the customer's own orders (decisions.md).

The browser sends only product ids and quantities. Names, prices, stock and the total are taken
from the catalog here, under a row lock, so a tampered cart cannot change what is charged and
two shoppers cannot both buy the last item.
"""

from __future__ import annotations

from uuid import uuid4

import asyncpg

from backend.app.adapters.base import NewOrder, ShopAdapter
from backend.app.models.errors import ToolError
from backend.app.models.shop import (
    CheckoutRequest,
    OrderPlaced,
    Profile,
    ProfileRequest,
    ShopOrder,
    ShopUser,
)
from backend.app.services import offers
from backend.app.services.events import enqueue

# Same rule as the seeded orders (supabase/seed/seed_data.py).
DELIVERY_CHARGE_DHAKA = 60
DELIVERY_CHARGE_OUTSIDE = 120
DHAKA = {"dhaka", "ঢাকা"}

_SHOP_ORDER_COLUMNS = (
    "id, status::text as status, payment_method, payment_status, total_bdt, items, address, "
    "courier_status, created_at"
)


def delivery_charge(city: str) -> int:
    return DELIVERY_CHARGE_DHAKA if city.strip().lower() in DHAKA else DELIVERY_CHARGE_OUTSIDE


async def get_profile(conn: asyncpg.Connection, user: ShopUser) -> Profile | None:
    row = await conn.fetchrow(
        "select name, phone, email, city from customers where auth_user_id = $1", user.id
    )
    return Profile(**dict(row)) if row else None


async def save_profile(conn: asyncpg.Connection, user: ShopUser, req: ProfileRequest) -> Profile:
    async with conn.transaction():
        # Lock the value even when no row exists yet, so concurrent sign-ups cannot race
        # through the uniqueness check and turn a normal conflict into a server error.
        await conn.execute("select pg_advisory_xact_lock(hashtextextended($1, 0))", req.phone)
        owner = await conn.fetchrow(
            "select id, auth_user_id from customers where phone = $1 for update", req.phone
        )
        # A phone already on file (a seeded customer, another account) is never taken over:
        # that would hand someone else's order history to whoever typed the number.
        if owner is not None and owner["auth_user_id"] != user.id:
            raise ToolError("PHONE_IN_USE")
        row = await conn.fetchrow(
            "insert into customers (name, phone, email, city, auth_user_id) "
            "values ($1, $2, $3, $4, $5) "
            "on conflict (auth_user_id) do update set name = excluded.name, "
            "phone = excluded.phone, city = excluded.city, email = excluded.email "
            "returning name, phone, email, city",
            req.name,
            req.phone,
            user.email,
            req.city,
            user.id,
        )
    return Profile(**dict(row))


async def place_order(
    conn: asyncpg.Connection,
    shop: ShopAdapter,
    user: ShopUser,
    req: CheckoutRequest,
    checkout_key: str | None,
) -> OrderPlaced:
    customer = await conn.fetchrow(
        "select id, city from customers where auth_user_id = $1", user.id
    )
    if customer is None:
        raise ToolError("PROFILE_REQUIRED")
    key = f"{customer['id']}:{checkout_key or uuid4()}"
    async with conn.transaction():
        await conn.execute("select pg_advisory_xact_lock(hashtextextended($1, 0))", key)
        if key is not None:
            earlier = await conn.fetchrow(
                f"select {_SHOP_ORDER_COLUMNS} from orders where checkout_key = $1", key
            )
            if earlier is not None:
                return OrderPlaced(order=ShopOrder(**dict(earlier)), already_placed=True)
        await offers.lock_pricing(conn)
        wanted = {i.product_id: i.qty for i in req.items}
        # Locked in id order, so two checkouts over the same products cannot deadlock.
        products = await conn.fetch(
            "select id, name_bn, name_en, price_bdt, stock from products "
            "where id = any($1::int[]) order by id for update",
            list(wanted),
        )
        if len(products) != len(wanted):
            raise ToolError("INVALID_INPUT")
        if any(p["stock"] < wanted[p["id"]] for p in products):
            raise ToolError("OUT_OF_STOCK")
        products = await offers.quote_products(conn, products)
        shipping = (
            0 if any(p["free_delivery"] for p in products) else delivery_charge(customer["city"])
        )
        total = sum(p["price_bdt"] * wanted[p["id"]] for p in products) + shipping
        if req.expected_total_bdt is not None and req.expected_total_bdt != total:
            raise ToolError("PRICE_CHANGED")
        await conn.executemany(
            "update products set stock = stock - $2 where id = $1",
            [(p["id"], wanted[p["id"]]) for p in products],
        )
        items = [
            {
                "product_id": p["id"],
                "name_bn": p["name_bn"],
                "name_en": p["name_en"],
                "qty": wanted[p["id"]],
                "unit_price_bdt": p["price_bdt"],
            }
            for p in products
        ]
        cod = req.payment_method == "cod"
        # Demo online payment: the storefront's bKash/Nagad screen takes no money; the order is
        # simply recorded as paid and confirmed, like a prepaid seeded order.
        order = await shop.create_order(
            NewOrder(
                customer_id=customer["id"],
                items=items,
                total_bdt=total,
                payment_method=req.payment_method,
                payment_status="unpaid" if cod else "paid",
                status="pending_cod" if cod else "confirmed",
                address=req.address,
                checkout_key=key,
            )
        )
        row = await conn.fetchrow(
            f"select {_SHOP_ORDER_COLUMNS} from orders where id = $1", order.id
        )
        await enqueue(conn, "order.placed", order.id, {"order_id": order.id})
    return OrderPlaced(order=ShopOrder(**dict(row)))


async def my_orders(conn: asyncpg.Connection, user: ShopUser) -> list[ShopOrder]:
    rows = await conn.fetch(
        f"select {_SHOP_ORDER_COLUMNS} from orders o "
        "where o.customer_id = (select id from customers where auth_user_id = $1) "
        "order by o.created_at desc limit 50",
        user.id,
    )
    return [ShopOrder(**dict(r)) for r in rows]
