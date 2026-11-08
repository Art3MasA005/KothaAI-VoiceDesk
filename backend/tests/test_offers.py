"""Only the owner/admin can change offers; checkout recalculates the price and shipping."""

import uuid

import pytest
from test_admin_approvals import as_ as admin_headers
from test_admin_approvals import staff  # noqa: F401
from test_shop import checkout, shoppers, signed_up  # noqa: F401

ADMIN = admin_headers("admin-token")


async def add(client, **body):
    return await client.post("/admin/v1/offers", headers=ADMIN, json=body)


async def catalog(client):
    r = await client.get("/shop/v1/catalog")
    assert r.status_code == 200, r.text
    return {p["id"]: p for p in r.json()}


async def test_public_catalog_contains_effective_prices_and_no_owner_metadata(client):
    products = await catalog(client)
    assert len(products) == 25
    assert products[3]["price_bdt"] == products[3]["base_price_bdt"] == 550
    assert products[3]["discount_percent"] == 0
    assert "created_by" not in products[3] and "phone" not in products[3]


async def test_discount_and_free_shipping_apply_to_future_checkout_only(client, aconn):
    await signed_up(client)
    old = (await checkout(client, items=[{"product_id": 3, "qty": 1}])).json()["order"]
    r = await add(client, type="discount", percent=20, product_ids=[3])
    assert r.status_code == 200, r.text
    assert (await add(client, type="free_delivery", all_products=True)).status_code == 200
    products = await catalog(client)
    assert products[3]["price_bdt"] == 440 and products[3]["discount_percent"] == 20
    assert products[10]["price_bdt"] == 1250 and products[10]["free_delivery"]
    placed = await checkout(
        client,
        items=[{"product_id": 3, "qty": 2}, {"product_id": 10, "qty": 1}],
        expected_total_bdt=2130,
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["order"]["total_bdt"] == 2130
    assert await aconn.fetchval("select total_bdt from orders where id=$1", old["id"]) == 610
    assert await aconn.fetchval("select price_bdt from products where id=3") == 550
    assert await aconn.fetchval("select count(*) from commerce_events") == 2


async def test_specific_product_free_shipping_and_highest_discount_do_not_stack(client):
    await signed_up(client)
    await add(client, type="free_delivery", product_ids=[3])
    await add(client, type="discount", percent=10, all_products=True)
    await add(client, type="discount", percent=30, product_ids=[3])
    p = await catalog(client)
    assert p[3]["price_bdt"] == 385 and p[10]["price_bdt"] == 1125
    assert p[3]["free_delivery"] and not p[10]["free_delivery"]
    with_qualifier = await checkout(
        client, items=[{"product_id": 3, "qty": 1}, {"product_id": 10, "qty": 1}]
    )
    assert with_qualifier.json()["order"]["total_bdt"] == 1510
    without = await checkout(client, items=[{"product_id": 10, "qty": 1}])
    assert without.json()["order"]["total_bdt"] == 1185


async def test_changed_quote_requires_review_without_stock_or_order_write(client, aconn):
    await signed_up(client)
    before = await aconn.fetchval("select stock from products where id=3")
    await add(client, type="discount", percent=10, all_products=True)
    r = await checkout(
        client, key="changed-quote", items=[{"product_id": 3, "qty": 1}], expected_total_bdt=610
    )
    assert r.status_code == 409 and r.json()["code"] == "PRICE_CHANGED"
    assert await aconn.fetchval("select stock from products where id=3") == before
    r = await checkout(
        client, key="changed-quote", items=[{"product_id": 3, "qty": 1}], expected_total_bdt=555
    )
    assert r.status_code == 200


async def test_offer_expiration_and_manual_stop_restore_the_base_price(client, aconn):
    created = await add(client, type="discount", percent=15, all_products=True, duration_hours=24)
    oid = created.json()["id"]
    assert (await catalog(client))[3]["price_bdt"] == 468
    active = await client.get("/admin/v1/offers", headers=ADMIN)
    assert len(active.json()) == 1
    stopped = await client.post(f"/admin/v1/offers/{oid}/stop", headers=ADMIN)
    assert stopped.status_code == 200 and not stopped.json()["active"]
    again = await client.post(f"/admin/v1/offers/{oid}/stop", headers=ADMIN)
    assert again.status_code == 409 and again.json()["code"] == "OFFER_INACTIVE"
    assert (await catalog(client))[3]["price_bdt"] == 550
    expired = await add(client, type="discount", percent=50, all_products=True)
    await aconn.execute(
        "update shop_offers set created_at=now()-interval '2h', "
        "ends_at=now()-interval '1h' where id=$1",
        uuid.UUID(expired.json()["id"]),
    )
    assert (await catalog(client))[3]["price_bdt"] == 550


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"type": "discount", "percent": 101, "all_products": True},
        {"type": "discount", "percent": True, "all_products": True},
        {"type": "discount", "percent": 10, "product_ids": [True]},
        {"type": "discount", "percent": 10, "product_ids": [1, 1]},
        {"type": "discount", "percent": 10, "product_ids": [9999]},
        {"type": "discount", "percent": 10, "all_products": True, "product_ids": [1]},
        {"type": "free_delivery", "percent": 10, "all_products": True},
        {"type": "refund", "all_products": True},
    ],
)
async def test_bad_offer_input_is_rejected(client, body):
    assert (await add(client, **body)).status_code == 422


async def test_unauthorized_and_viewer_cannot_manage_offers(client, aconn):
    for token, code in [(None, 401), ("customer", 401), ("viewer-token", 403)]:
        headers = admin_headers(token) if token else {}
        assert (await client.get("/admin/v1/offers", headers=headers)).status_code == code
        assert (
            await client.post(
                "/admin/v1/offers",
                headers=headers,
                json={"type": "discount", "percent": 10, "all_products": True},
            )
        ).status_code == code
        assert (
            await client.post(f"/admin/v1/offers/{uuid.uuid4()}/stop", headers=headers)
        ).status_code == code
    assert await aconn.fetchval("select count(*) from shop_offers") == 0


async def test_stop_rejects_missing_and_invalid_ids(client):
    assert (await client.post("/admin/v1/offers/bad/stop", headers=ADMIN)).status_code == 422
    assert (
        await client.post(f"/admin/v1/offers/{uuid.uuid4()}/stop", headers=ADMIN)
    ).status_code == 404
