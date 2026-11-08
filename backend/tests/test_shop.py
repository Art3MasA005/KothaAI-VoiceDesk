"""Storefront accounts and checkout: prices and stock come from the backend, one order per
checkout, and a customer only ever sees their own orders."""

import uuid

import httpx
import pytest

from backend.app.api.shop import get_shop_verifier
from backend.app.config import Settings
from backend.app.models.shop import ShopUser
from backend.app.services.staff_auth import shop_verifier

ALICE = ShopUser(id=uuid.uuid4(), email="alice@shop.test")
BOB = ShopUser(id=uuid.uuid4(), email="bob@shop.test")
TOKENS = {"alice": ALICE, "bob": BOB}
ALICE_PROFILE = {"name": "Alice", "phone": "০১৯১১-২২২৩৩৩", "city": "Dhaka"}


@pytest.fixture(autouse=True)
def shoppers(client):
    async def verify(token):
        return TOKENS.get(token)

    client.app.dependency_overrides[get_shop_verifier] = lambda: verify


def as_(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}


async def signed_up(client, token="alice", profile=None):
    r = await client.put("/shop/v1/profile", json=profile or ALICE_PROFILE, headers=as_(token))
    assert r.status_code == 200, r.text
    return r.json()


async def product(aconn, pid):
    return await aconn.fetchrow("select price_bdt, stock from products where id = $1", pid)


async def checkout(client, token="alice", key=None, **body):
    body = {"address": "House 1, Road 2, Dhanmondi", "payment_method": "cod", **body}
    headers = as_(token, **({"Idempotency-Key": key} if key else {}))
    return await client.post("/shop/v1/orders", json=body, headers=headers)


# --- profile ----------------------------------------------------------------------------------


async def test_profile_is_created_with_the_verified_email_and_a_normalized_phone(client):
    r = await client.get("/shop/v1/profile", headers=as_("alice"))
    assert r.status_code == 409 and r.json()["code"] == "PROFILE_REQUIRED"
    profile = await signed_up(client)
    assert profile == {
        "name": "Alice",
        "phone": "01911222333",
        "email": "alice@shop.test",
        "city": "Dhaka",
    }
    again = await signed_up(client, profile={**ALICE_PROFILE, "city": "Khulna"})
    assert again["city"] == "Khulna"
    assert (await client.get("/shop/v1/profile", headers=as_("alice"))).json() == again


async def test_a_phone_already_on_file_cannot_be_claimed(client, aconn):
    seeded = await aconn.fetchval("select phone from customers where auth_user_id is null limit 1")
    r = await client.put(
        "/shop/v1/profile", json={**ALICE_PROFILE, "phone": seeded}, headers=as_("alice")
    )
    assert r.status_code == 409 and r.json()["code"] == "PHONE_IN_USE"
    await signed_up(client)
    r = await client.put("/shop/v1/profile", json=ALICE_PROFILE, headers=as_("bob"))
    assert r.status_code == 409 and r.json()["code"] == "PHONE_IN_USE"


async def test_profile_bad_input(client):
    for body in [
        {**ALICE_PROFILE, "phone": "12345"},
        {**ALICE_PROFILE, "phone": "01211222333"},  # no such operator prefix
        {**ALICE_PROFILE, "name": "A"},
        {**ALICE_PROFILE, "email": "someone@else.test"},  # the email comes from Supabase only
        {"name": "Alice"},
    ]:
        r = await client.put("/shop/v1/profile", json=body, headers=as_("alice"))
        assert r.status_code == 422, body


# --- checkout ---------------------------------------------------------------------------------


async def test_a_cart_of_several_products_becomes_one_order_priced_by_the_backend(client, aconn):
    await signed_up(client)
    p1, p10 = await product(aconn, 1), await product(aconn, 10)
    r = await checkout(client, items=[{"product_id": 1, "qty": 2}, {"product_id": 10, "qty": 1}])
    assert r.status_code == 200, r.text
    order = r.json()["order"]
    assert order["id"].startswith("DB-") and order["status"] == "pending_cod"
    assert order["payment_status"] == "unpaid"
    assert [(i["product_id"], i["qty"], i["unit_price_bdt"]) for i in order["items"]] == [
        (1, 2, p1["price_bdt"]),
        (10, 1, p10["price_bdt"]),
    ]
    assert order["total_bdt"] == 2 * p1["price_bdt"] + p10["price_bdt"] + 60  # Dhaka delivery
    assert (await product(aconn, 1))["stock"] == p1["stock"] - 2
    assert (await product(aconn, 10))["stock"] == p10["stock"] - 1
    event = await aconn.fetchrow(
        "select actor_type::text, event, after from order_events where order_id = $1", order["id"]
    )
    assert (event["actor_type"], event["event"], event["after"]) == (
        "system",
        "order_placed",
        {"status": "pending_cod"},
    )


async def test_demo_online_payment_places_a_paid_confirmed_order(client):
    await signed_up(client, profile={**ALICE_PROFILE, "city": "Rajshahi"})
    r = await checkout(client, items=[{"product_id": 3, "qty": 1}], payment_method="bkash")
    order = r.json()["order"]
    assert (order["status"], order["payment_status"]) == ("confirmed", "paid")


async def test_a_retried_checkout_places_one_order(client, aconn):
    await signed_up(client)
    before = (await product(aconn, 2))["stock"]
    key = str(uuid.uuid4())
    first = await checkout(client, key=key, items=[{"product_id": 2, "qty": 1}])
    again = await checkout(client, key=key, items=[{"product_id": 2, "qty": 1}])
    assert again.json() == {**first.json(), "already_placed": True}
    assert (await product(aconn, 2))["stock"] == before - 1


async def test_cancelling_a_checkout_restores_stock_once(client, aconn):
    from agent_helpers import verified_session

    await signed_up(client)
    before = (await product(aconn, 2))["stock"]
    placed = await checkout(client, items=[{"product_id": 2, "qty": 2}])
    oid = placed.json()["order"]["id"]
    headers = await verified_session(client, aconn, oid)
    prepared = await client.post(
        "/agent/v1/actions/prepare", headers=headers, json={"type": "cancel_order"}
    )
    for _ in range(2):
        result = await client.post(
            "/agent/v1/actions/commit",
            headers=headers,
            json={"action_id": prepared.json()["action_id"]},
        )
        assert result.status_code == 200
    assert (await product(aconn, 2))["stock"] == before


async def test_out_of_stock_places_nothing(client, aconn):
    await signed_up(client)
    await aconn.execute("update products set stock = 1 where id = 5")
    orders_before = await aconn.fetchval("select count(*) from orders")
    r = await checkout(client, items=[{"product_id": 4, "qty": 1}, {"product_id": 5, "qty": 2}])
    assert r.status_code == 409 and r.json()["code"] == "OUT_OF_STOCK"
    assert (await product(aconn, 5))["stock"] == 1
    assert await aconn.fetchval("select count(*) from orders") == orders_before


async def test_checkout_bad_input(client, aconn):
    await signed_up(client)
    stock_before = await aconn.fetchval("select sum(stock) from products")
    for body in [
        {"items": []},
        {"items": [{"product_id": 1, "qty": 0}]},
        {"items": [{"product_id": 1, "qty": 11}]},
        {"items": [{"product_id": 1, "qty": 1}, {"product_id": 1, "qty": 1}]},
        {"items": [{"product_id": 1, "qty": 1, "unit_price_bdt": 1}]},  # prices are not ours
        {"items": [{"product_id": 9999, "qty": 1}]},
        {"items": [{"product_id": 1, "qty": 1}], "payment_method": "card"},
        {"items": [{"product_id": 1, "qty": 1}], "total_bdt": 1},
    ]:
        r = await checkout(client, **body)
        assert r.status_code == 422, body
    r = await checkout(client, key="bad key!", items=[{"product_id": 1, "qty": 1}])
    assert r.status_code == 422
    assert await aconn.fetchval("select sum(stock) from products") == stock_before


async def test_checkout_needs_an_account_and_a_profile(client):
    r = await client.post("/shop/v1/orders", json={"items": [{"product_id": 1, "qty": 1}]})
    assert r.status_code == 401 and r.json()["code"] == "SIGN_IN_REQUIRED"
    r = await checkout(client, token="forged", items=[{"product_id": 1, "qty": 1}])
    assert r.status_code == 401
    r = await checkout(client, items=[{"product_id": 1, "qty": 1}])
    assert r.status_code == 409 and r.json()["code"] == "PROFILE_REQUIRED"


async def test_checkout_is_rate_limited_per_account(client):
    await signed_up(client)
    codes = [
        (await checkout(client, items=[{"product_id": 22, "qty": 1}])).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [200] * 10 and codes[10] == 429


# --- my orders --------------------------------------------------------------------------------


async def test_customers_see_only_their_own_orders(client):
    await signed_up(client)
    await signed_up(client, "bob", {"name": "Bob", "phone": "01822333444", "city": "Sylhet"})
    mine = (await checkout(client, items=[{"product_id": 20, "qty": 1}])).json()["order"]["id"]
    alice = (await client.get("/shop/v1/orders", headers=as_("alice"))).json()
    bob = (await client.get("/shop/v1/orders", headers=as_("bob"))).json()
    assert [o["id"] for o in alice] == [mine] and bob == []
    assert (await client.get("/shop/v1/orders")).status_code == 401


# --- the Supabase check -----------------------------------------------------------------------

AUTH = Settings(_env_file=None, supabase_url="https://p.supabase.co", supabase_anon_key="anon")


def answering(body):
    return httpx.MockTransport(lambda _req: httpx.Response(200, json=body))


async def test_a_shop_account_needs_a_confirmed_email():
    uid = str(uuid.uuid4())
    confirmed = {"id": uid, "email": "c@shop.test", "email_confirmed_at": "2026-10-29T10:00:00Z"}
    assert await shop_verifier(AUTH, answering(confirmed))("t") == ShopUser(
        id=uid, email="c@shop.test"
    )
    unconfirmed = {"id": uid, "email": "c@shop.test", "email_confirmed_at": None}
    assert await shop_verifier(AUTH, answering(unconfirmed))("t") is None
    assert await shop_verifier(Settings(_env_file=None), answering(confirmed))("t") is None
