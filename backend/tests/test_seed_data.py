"""Seed data is valid before it ever reaches a database (PRD Section 3)."""

import re
from collections import Counter
from datetime import UTC, datetime

import pytest
from seed_data import (
    DELIVERY_CHARGE_DHAKA,
    DELIVERY_CHARGE_OUTSIDE,
    INJECTION_LINE,
    PINNED_ORDERS,
    build_seed,
)

NOW = datetime(2026, 10, 22, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def seed():
    return build_seed(NOW)


def test_counts(seed):
    assert len(seed.products) == 25
    assert len(seed.orders) == 50
    assert 6 <= len(seed.kb_documents) <= 8


def test_build_is_deterministic():
    a, b = build_seed(NOW), build_seed(NOW)
    assert a.orders == b.orders and a.order_events == b.order_events


def test_phones_and_emails_are_well_formed_and_unique(seed):
    phones = [c["phone"] for c in seed.customers]
    assert all(re.fullmatch(r"01[0-9]{9}", p) for p in phones)
    assert len(set(phones)) == len(phones)
    assert all(c["email"].endswith("@example.com") for c in seed.customers)


def test_demo_email_is_plus_addressed():
    emails = [c["email"] for c in build_seed(NOW, "me@gmail.com").customers]
    assert emails[0] == "me+cust01@gmail.com"
    assert len(set(emails)) == len(emails)


def test_every_status_is_present(seed):
    counts = Counter(o["status"] for o in seed.orders)
    assert set(counts) == {
        "pending_cod",
        "confirmed",
        "packed",
        "shipped",
        "delivered",
        "cancelled",
    }
    assert min(counts.values()) >= 3


def test_pending_cod_orders_are_cod(seed):
    pending = [o for o in seed.orders if o["status"] == "pending_cod"]
    assert pending and all(o["payment_method"] == "cod" for o in pending)


def test_dhaka_and_outside_dhaka_addresses(seed):
    cities = {c["id"]: c["city"] for c in seed.customers}
    kinds = {cities[o["customer_id"]] == "Dhaka" for o in seed.orders}
    assert kinds == {True, False}


def test_totals_are_subtotal_plus_delivery_charge(seed):
    cities = {c["id"]: c["city"] for c in seed.customers}
    for o in seed.orders:
        subtotal = sum(i["qty"] * i["unit_price_bdt"] for i in o["items"])
        charge = (
            DELIVERY_CHARGE_DHAKA
            if cities[o["customer_id"]] == "Dhaka"
            else DELIVERY_CHARGE_OUTSIDE
        )
        assert o["total_bdt"] == subtotal + charge, o["id"]


def test_order_items_reference_real_products(seed):
    prices = {p["id"]: p["price_bdt"] for p in seed.products}
    for o in seed.orders:
        for item in o["items"]:
            assert prices[item["product_id"]] == item["unit_price_bdt"]


def test_pinned_demo_orders(seed):
    by_id = {o["id"]: o for o in seed.orders}
    customers = {c["id"]: c for c in seed.customers}
    for oid, (cust_idx, status, payment, _courier) in PINNED_ORDERS.items():
        assert by_id[oid]["status"] == status
        assert by_id[oid]["payment_method"] == payment
        assert by_id[oid]["customer_id"] == seed.customers[cust_idx]["id"]
    assert customers[by_id["DB-10234"]["customer_id"]]["city"] == "Dhaka"
    assert customers[by_id["DB-10240"]["customer_id"]]["city"] == "Rajshahi"


def test_event_history_ends_in_the_current_status(seed):
    last = {}
    for e in seed.order_events:  # events are generated in chronological order per order
        last[e["order_id"]] = e["after"]["status"]
    assert {o["id"]: o["status"] for o in seed.orders} == last


def test_order_timestamps_are_in_the_past(seed):
    assert all(o["created_at"] < NOW for o in seed.orders)
    assert all(e["created_at"] <= NOW for e in seed.order_events)


def test_exactly_one_kb_document_carries_the_injection(seed):
    hits = [d for d in seed.kb_documents if INJECTION_LINE in d["content"]]
    assert len(hits) == 1
