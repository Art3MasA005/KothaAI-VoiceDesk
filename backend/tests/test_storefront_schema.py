"""Migration 0009 (storefront) and the catalog seed: what the shop shows, and who may read it."""

import json
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import errors
from seed import load_seed
from seed_data import build_seed


def as_role(conn, role, app_role=None):
    claims = json.dumps({"app_metadata": {"role": app_role}} if app_role else {})
    conn.execute("select set_config('request.jwt.claims', %s, true)", (claims,))
    conn.execute(f"set local role {role}")


def test_anyone_may_browse_the_catalog_but_nothing_else(conn):
    as_role(conn, "anon")
    assert conn.execute("select count(*) from products").fetchone()[0] == 25
    for table in ("orders", "customers", "order_events"):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(f"select * from {table}")
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute("update products set price_bdt = 1")


def test_a_signed_in_customer_sees_the_catalog_and_no_staff_data(conn):
    as_role(conn, "authenticated")  # a shop account has no staff role
    assert conn.execute("select count(*) from products").fetchone()[0] == 25
    for table in ("orders_redacted", "call_sessions", "transcripts", "metrics_daily"):
        assert conn.execute(f"select count(*) from {table}").fetchone()[0] == 0, table


def test_catalog_display_fields_are_seeded_within_their_limits(conn):
    rows = conn.execute(
        "select description_bn, description_en, compare_at_bdt, price_bdt, rating_demo "
        "from products"
    ).fetchall()
    assert all(bn and en for bn, en, *_ in rows)
    assert all(rating is not None and 4 <= rating <= 5 for *_, rating in rows)
    was_prices = [(was, price) for _, _, was, price, _ in rows if was is not None]
    assert was_prices and all(was > price for was, price in was_prices)
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute("update products set compare_at_bdt = price_bdt where id = 1")


def test_prepaid_orders_start_paid_and_cod_orders_unpaid_until_delivered(conn):
    rows = conn.execute(
        "select payment_method, status::text, payment_status from orders"
    ).fetchall()
    for method, status, paid in rows:
        expected = "paid" if method != "cod" or status == "delivered" else "unpaid"
        assert paid == expected, (method, status, paid)


def test_new_order_numbers_continue_after_the_seeded_ones(conn):
    highest = conn.execute("select max(substring(id from 4)::int) from orders").fetchone()[0]
    assert conn.execute("select nextval('order_number_seq')").fetchone()[0] > highest


def test_reseeding_refreshes_display_fields_but_never_price_or_stock(migrated_db):
    with psycopg.connect(migrated_db) as c:
        c.execute("update products set stock = 3, description_en = 'stale' where id = 1")
        load_seed(c, build_seed(datetime.now(UTC)))
        stock, text = c.execute(
            "select stock, description_en from products where id = 1"
        ).fetchone()
        assert stock == 3 and text != "stale"
        c.rollback()
