"""Load the Deshi Bazar demo data (customers, products, orders, order history, KB documents).

Usage: uv run python supabase/seed/seed.py [--reset]   (reads DATABASE_URL, SEED_DEMO_EMAIL)

Idempotent: rows are keyed by deterministic ids, so re-running changes nothing. --reset wipes
the seeded tables first (order history is append-only, so it is truncated, not deleted).
KB embeddings are not created here; the RAG milestone (M3) fills them.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from seed_data import SeedData, build_seed

CATALOG_DISPLAY = ("description_bn", "description_en", "image_url", "compare_at_bdt", "rating_demo")

RESET_TABLES = (
    "order_events, orders, customers, products, kb_documents, "
    "approval_requests, pending_actions, otp_challenges, tool_calls, transcripts, "
    "call_outcomes, tickets, call_sessions"
)


def load_seed(conn: psycopg.Connection, data: SeedData, reset: bool = False) -> dict[str, int]:
    """Insert `data`; returns how many rows each table gained."""
    added: dict[str, int] = {}
    with conn.transaction(), conn.cursor() as cur:
        if reset:
            cur.execute(f"truncate {RESET_TABLES} restart identity cascade")

        added["customers"] = _insert(
            cur, "customers", data.customers, ("id", "name", "phone", "email", "city"), "id"
        )
        # Display fields are refreshed on every run, so photos and texts reach an existing shop;
        # price and stock are never overwritten.
        added["products"] = _insert(
            cur,
            "products",
            data.products,
            ("id", "category", "name_bn", "name_en", "price_bdt", "stock", *CATALOG_DISPLAY),
            "id",
            update=CATALOG_DISPLAY,
        )

        # Order history is only written for orders inserted now, so a re-run never duplicates it.
        new_orders = _insert(
            cur,
            "orders",
            data.orders,
            (
                "id",
                "customer_id",
                "items",
                "total_bdt",
                "payment_method",
                "payment_status",
                "status",
                "address",
                "courier_status",
                "updated_by",
                "created_at",
            ),
            "id",
            returning="id",
        )
        added["orders"] = len(new_orders)
        # Checkout numbers must start after the seeded orders, whichever ran first.
        cur.execute(
            "select setval('order_number_seq', greatest("
            "(select coalesce(max(substring(id from 4)::int), 0) from orders), "
            "(select last_value from order_number_seq)))"
        )
        fresh = set(new_orders)
        added["order_events"] = _insert(
            cur,
            "order_events",
            [e for e in data.order_events if e["order_id"] in fresh],
            ("order_id", "actor_type", "event", "before", "after", "created_at"),
            None,
        )
        added["kb_documents"] = _insert(
            cur, "kb_documents", data.kb_documents, ("title", "content"), "title"
        )
    return added


def _insert(cur, table, rows, columns, conflict, returning=None, update=()):
    """Insert rows one by one; returns the count, or the `returning` values if requested.
    On a conflict the row is left alone, except for the `update` columns."""
    cols = ", ".join(columns)
    marks = ", ".join(["%s"] * len(columns))
    sql = f"insert into {table} ({cols}) values ({marks})"
    if conflict and update:
        sets = ", ".join(f"{c} = excluded.{c}" for c in update)
        # xmax = 0 only on a freshly inserted row, so updates are not counted as gained.
        sql += f" on conflict ({conflict}) do update set {sets} returning (xmax = 0)"
    elif conflict:
        sql += f" on conflict ({conflict}) do nothing"
    if returning:
        sql += f" returning {returning}"
    inserted = []
    count = 0
    for row in rows:
        cur.execute(sql, [_adapt(row[c]) for c in columns])
        if returning:
            inserted.extend(r[0] for r in cur.fetchall())
        elif update:
            count += sum(1 for (fresh,) in cur.fetchall() if fresh)
        else:
            count += cur.rowcount
    return inserted if returning else count


def _adapt(value):
    return Jsonb(value) if isinstance(value, dict | list) else value


def main() -> int:
    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 1
    data = build_seed(datetime.now(UTC), os.environ.get("SEED_DEMO_EMAIL") or None)
    try:
        conn = psycopg.connect(url)
    except psycopg.Error as exc:
        # The raw message can quote the connection string, password included, so never print it.
        print(f"could not connect: {type(exc).__name__} (check DATABASE_URL)", file=sys.stderr)
        return 1
    with conn:
        added = load_seed(conn, data, reset="--reset" in sys.argv)
    print("added:", ", ".join(f"{t}={n}" for t, n in added.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
