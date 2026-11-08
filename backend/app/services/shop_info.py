"""Read-only shop facts for the customer agent: products, prices after offers, live offers.

Nothing here needs verification (the storefront shows the same public catalog) and nothing
writes: prices and offers are changed only by staff or the owner (CLAUDE.md rule 12).
"""

from __future__ import annotations

import re

import asyncpg

from backend.app.adapters.base import ShopAdapter
from backend.app.models.agent import (
    OfferInfo,
    OffersResult,
    ProductInfo,
    ProductSearchRequest,
    ProductSearchResult,
)
from backend.app.services import offers
from backend.app.services.sessions import Session

MAX_RESULTS = 5
CATEGORIES = ["clothing", "electronics", "grocery"]
PRICE_NOTE = (
    "Shop data. price_bdt already includes any active discount; discounts never stack. "
    "Offers apply to new checkouts only. You cannot change prices, offers or the cart."
)


def _compact(text: str) -> str:
    return re.sub(r"[\s\-_/.,'’()]+", "", text.lower())


def _score(query: str, product: dict) -> int:
    """How many query words appear in the product's names, description or category."""
    haystack = " ".join(
        str(product.get(k) or "")
        for k in ("name_en", "name_bn", "category", "description_en", "description_bn")
    ).lower()
    compact = _compact(haystack)
    words = [w for w in re.split(r"[\s,]+", query.lower()) if len(w) >= 2]
    return sum(1 for w in words if w in haystack or _compact(w) in compact)


async def search_products(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: ProductSearchRequest
) -> ProductSearchResult:
    rows = await conn.fetch("select * from products order by id")
    quoted = await offers.quote_products(conn, rows)
    if req.category:
        quoted = [p for p in quoted if p["category"] == req.category]
    if req.query:
        scored = [(_score(req.query, p), p) for p in quoted]
        quoted = [p for s, p in sorted(scored, key=lambda sp: -sp[0]) if s > 0]
    return ProductSearchResult(
        products=[
            ProductInfo(
                product_id=p["id"],
                name_bn=p["name_bn"],
                name_en=p["name_en"],
                category=p["category"],
                price_bdt=p["price_bdt"],
                base_price_bdt=p["base_price_bdt"],
                discount_percent=p["discount_percent"],
                free_delivery=p["free_delivery"],
                in_stock=p["stock"] > 0,
            )
            for p in quoted[:MAX_RESULTS]
        ],
        total_matches=len(quoted),
        categories=CATEGORIES,
        note=PRICE_NOTE,
    )


async def get_offers(conn: asyncpg.Connection, shop: ShopAdapter, session: Session) -> OffersResult:
    rules = await offers.active_offers(conn)
    names = {
        r["id"]: f"{r['name_en']} / {r['name_bn']}"
        for r in await conn.fetch("select id, name_en, name_bn from products")
    }
    return OffersResult(
        offers=[
            OfferInfo(
                type=r.type,
                percent=r.percent,
                all_products=r.all_products,
                products=[names[pid] for pid in r.product_ids if pid in names],
                ends_at=r.ends_at,
            )
            for r in rules
        ],
        offer_count=len(rules),
        note=PRICE_NOTE + " No offers listed means no sale is running right now.",
    )
