"""Read-only shop tools for the customer agent: search_products and get_offers."""

import pytest
from agent_helpers import open_session

from backend.app.models.commerce import OfferRequest
from backend.app.services import offers


async def products(client, headers, body):
    return await client.post("/agent/v1/shop/products", json=body, headers=headers)


async def test_search_finds_products_by_english_or_bangla_words(client, aconn):
    headers = await open_session(client, channel="chat")
    name_en, name_bn = await aconn.fetchrow("select name_en, name_bn from products where id = 1")
    for query in (name_en.split()[-1], name_bn.split()[-1]):
        r = await products(client, headers, {"query": query})
        assert r.status_code == 200
        body = r.json()
        assert body["total_matches"] >= 1
        assert 1 in [p["product_id"] for p in body["products"]]
    assert len(body["products"]) <= 5 and "includes any active discount" in body["note"]


async def test_search_by_category_and_without_arguments(client):
    headers = await open_session(client, channel="voice")
    r = await products(client, headers, {"category": "grocery"})
    assert r.status_code == 200
    assert {p["category"] for p in r.json()["products"]} == {"grocery"}
    everything = await products(client, headers, {})
    assert everything.status_code == 200
    assert everything.json()["categories"] == ["clothing", "electronics", "grocery"]


async def test_prices_include_the_active_discount(client, aconn):
    base = await aconn.fetchval("select price_bdt from products where id = 1")
    await offers.create_offer(
        aconn, OfferRequest(type="discount", percent=10, product_ids=[1]), "test"
    )
    headers = await open_session(client, channel="chat")
    found = (await products(client, headers, {})).json()["products"]
    p1 = next(p for p in found if p["product_id"] == 1)
    assert p1["discount_percent"] == 10 and p1["base_price_bdt"] == base
    assert p1["price_bdt"] == (base * 90 + 50) // 100


async def test_offers_lists_live_offers_with_product_names(client, aconn):
    headers = await open_session(client, channel="chat")
    empty = await client.get("/agent/v1/shop/offers", headers=headers)
    assert empty.status_code == 200 and empty.json()["offers"] == []
    assert "no sale is running" in empty.json()["note"]
    await offers.create_offer(
        aconn, OfferRequest(type="discount", percent=20, all_products=True), "test"
    )
    await offers.create_offer(aconn, OfferRequest(type="free_delivery", product_ids=[1]), "test")
    body = (await client.get("/agent/v1/shop/offers", headers=headers)).json()
    assert body["offer_count"] == 2
    kinds = {o["type"]: o for o in body["offers"]}
    assert kinds["discount"]["percent"] == 20 and kinds["discount"]["all_products"]
    name_en = await aconn.fetchval("select name_en from products where id = 1")
    assert kinds["free_delivery"]["products"][0].startswith(name_en)


async def test_stopped_offer_is_not_listed(client, aconn):
    rule = await offers.create_offer(
        aconn, OfferRequest(type="discount", percent=15, all_products=True), "test"
    )
    await offers.stop_offer(aconn, rule.id, "test")
    headers = await open_session(client, channel="chat")
    body = (await client.get("/agent/v1/shop/offers", headers=headers)).json()
    assert body["offers"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"query": "x" * 101},
        {"category": "furniture"},
        {"query": "shirt", "price_bdt": 1},
        {"query": 5},
    ],
)
async def test_bad_input_is_refused(client, body):
    headers = await open_session(client, channel="chat")
    r = await products(client, headers, body)
    assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT"


async def test_without_a_session_both_tools_are_unauthorized(client):
    r = await client.post("/agent/v1/shop/products", json={"query": "shirt"})
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHORIZED"
    r = await client.get("/agent/v1/shop/offers")
    assert r.status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert (await client.get("/agent/v1/shop/offers", headers=bad)).status_code == 401


async def test_shop_tools_are_audited_without_customer_data(client, aconn):
    headers = await open_session(client, channel="chat")
    await products(client, headers, {"query": "shirt"})
    await client.get("/agent/v1/shop/offers", headers=headers)
    rows = await aconn.fetch(
        "select tool, result_status, result_summary from tool_calls "
        "where tool in ('search_products', 'get_offers') order by id"
    )
    assert [r["tool"] for r in rows] == ["search_products", "get_offers"]
    assert all(r["result_status"] == "ok" for r in rows)
    assert set(rows[0]["result_summary"]) == {"total_matches"}
    assert rows[1]["result_summary"] == {"offer_count": 0}


async def test_a_closed_session_cannot_use_shop_tools(client):
    headers = await open_session(client, channel="voice")
    assert (await client.post("/agent/v1/sessions/end", headers=headers)).status_code == 200
    r = await client.get("/agent/v1/shop/offers", headers=headers)
    assert r.status_code == 401
