"""Owner-authorized offers. Prices are computed here, never accepted from Telegram or a cart."""

from datetime import timedelta
from uuid import UUID

import asyncpg

from backend.app.models.commerce import CatalogProduct, Offer, OfferRequest
from backend.app.models.errors import ToolError

PRICING_LOCK = "kothabot-shop-pricing"
OFFER_COLUMNS = "id, type, percent, all_products, product_ids, active, created_at, ends_at"


async def lock_pricing(conn: asyncpg.Connection, *, write: bool = False) -> None:
    fn = "pg_advisory_xact_lock" if write else "pg_advisory_xact_lock_shared"
    await conn.execute(f"select {fn}(hashtextextended($1, 0))", PRICING_LOCK)


async def active_offers(conn: asyncpg.Connection) -> list[Offer]:
    rows = await conn.fetch(
        f"select {OFFER_COLUMNS} from shop_offers "
        "where active and (ends_at is null or ends_at > now()) order by created_at desc, id"
    )
    return [Offer(**dict(row)) for row in rows]


async def quote_products(conn: asyncpg.Connection, products) -> list[dict]:
    rules = await active_offers(conn)
    quoted = []
    for record in products:
        p = dict(record)
        matching = [r for r in rules if r.all_products or p["id"] in r.product_ids]
        percent = max((r.percent or 0 for r in matching), default=0)
        base = p["price_bdt"]
        quoted.append(
            {
                **p,
                "base_price_bdt": base,
                "price_bdt": (base * (100 - percent) + 50) // 100,
                "compare_at_bdt": base if percent else p.get("compare_at_bdt"),
                "discount_percent": percent,
                "free_delivery": any(r.type == "free_delivery" for r in matching),
            }
        )
    return quoted


async def catalog(conn: asyncpg.Connection) -> list[CatalogProduct]:
    rows = await conn.fetch("select * from products order by id")
    return [CatalogProduct(**p) for p in await quote_products(conn, rows)]


async def create_offer(conn: asyncpg.Connection, req: OfferRequest, actor_id: str) -> Offer:
    async with conn.transaction():
        await lock_pricing(conn, write=True)
        if req.product_ids:
            found = await conn.fetchval(
                "select count(*) from products where id = any($1::int[])", req.product_ids
            )
            if found != len(req.product_ids):
                raise ToolError("INVALID_INPUT")
        row = await conn.fetchrow(
            "insert into shop_offers "
            "(type, percent, all_products, product_ids, created_by, ends_at) "
            "values ($1,$2,$3,$4,$5,case when $6::interval is null then null else now()+$6 end) "
            f"returning {OFFER_COLUMNS}",
            req.type,
            req.percent,
            req.all_products,
            req.product_ids,
            actor_id,
            timedelta(hours=req.duration_hours) if req.duration_hours else None,
        )
        offer = Offer(**dict(row))
        await conn.execute(
            "insert into commerce_events (actor_id,event,details) values ($1,'offer_created',$2)",
            actor_id,
            offer.model_dump(mode="json"),
        )
    return offer


async def stop_offer(conn: asyncpg.Connection, offer_id: UUID, actor_id: str) -> Offer:
    async with conn.transaction():
        await lock_pricing(conn, write=True)
        row = await conn.fetchrow(
            f"select {OFFER_COLUMNS} from shop_offers where id=$1 for update", offer_id
        )
        if row is None:
            raise ToolError("OFFER_NOT_FOUND")
        if not row["active"]:
            raise ToolError("OFFER_INACTIVE")
        await conn.execute("update shop_offers set active=false where id=$1", offer_id)
        await conn.execute(
            "insert into commerce_events (actor_id,event,details) values ($1,'offer_stopped',$2)",
            actor_id,
            {"offer_id": str(offer_id)},
        )
        return Offer(**{**dict(row), "active": False})
