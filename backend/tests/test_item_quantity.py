"""Quantity changes go through the real verified, audited two-step HTTP API."""

import pytest
from agent_helpers import open_session, verified_session


@pytest.fixture
async def order(aconn):
    row = await aconn.fetchrow(
        "select id, items, total_bdt from orders where status = 'pending_cod' "
        "and jsonb_array_length(items) > 1 limit 1"
    )
    return dict(row)


async def prepare(client, headers, item, qty):
    return await client.post(
        "/agent/v1/actions/prepare",
        headers=headers,
        json={"type": "change_item_quantity", "params": {"product_id": item, "qty": qty}},
    )


async def commit(client, headers, action):
    return await client.post(
        "/agent/v1/actions/commit", headers=headers, json={"action_id": action}
    )


async def test_change_one_item_uses_saved_price_and_replays_once(client, aconn, order):
    h = await verified_session(client, aconn, order["id"])
    item = order["items"][0]
    pid, qty = item["product_id"], item["qty"] + 1
    stock = await aconn.fetchval("select stock from products where id = $1", pid)
    p = await prepare(client, h, pid, qty)
    assert p.status_code == 200, p.text
    assert (
        await aconn.fetchval("select items from orders where id = $1", order["id"])
        == order["items"]
    )
    # Catalog price changes must not change an existing order's price.
    await aconn.execute("update products set price_bdt = 1 where id = $1", pid)
    aid = p.json()["action_id"]
    assert (await commit(client, h, aid)).status_code == 200
    assert (await commit(client, h, aid)).json()["replayed"] is True
    updated = await aconn.fetchrow("select items, total_bdt from orders where id = $1", order["id"])
    assert updated["items"][0] == {**item, "qty": qty}
    assert updated["items"][1:] == order["items"][1:]
    assert updated["total_bdt"] == order["total_bdt"] + item["unit_price_bdt"]
    assert await aconn.fetchval("select stock from products where id = $1", pid) == stock - 1
    assert (
        await aconn.fetchval(
            "select count(*) from order_events where order_id = $1 "
            "and event = 'item_quantity_changed'",
            order["id"],
        )
        == 1
    )


async def test_remove_one_item_returns_inventory(client, aconn, order):
    h = await verified_session(client, aconn, order["id"])
    item = order["items"][0]
    stock = await aconn.fetchval("select stock from products where id = $1", item["product_id"])
    p = await prepare(client, h, item["product_id"], 0)
    assert (await commit(client, h, p.json()["action_id"])).status_code == 200
    updated = await aconn.fetchrow("select items, total_bdt from orders where id = $1", order["id"])
    assert updated["items"] == order["items"][1:]
    assert updated["total_bdt"] == order["total_bdt"] - item["qty"] * item["unit_price_bdt"]
    assert (
        await aconn.fetchval("select stock from products where id = $1", item["product_id"])
        == stock + item["qty"]
    )


@pytest.mark.parametrize(
    "state,paid,code",
    [
        ("shipped", "unpaid", "ORDER_ALREADY_SHIPPED"),
        ("cancelled", "unpaid", "ORDER_ALREADY_CANCELLED"),
        ("confirmed", "paid", "APPROVAL_REQUIRED"),
    ],
)
async def test_rechecks_state_at_commit(client, aconn, order, state, paid, code):
    h = await verified_session(client, aconn, order["id"])
    p = await prepare(client, h, order["items"][0]["product_id"], 0)
    await aconn.execute(
        "update orders set status = $2::order_status, payment_status = $3 where id = $1",
        order["id"],
        state,
        paid,
    )
    assert (await commit(client, h, p.json()["action_id"])).json()["code"] == code
    assert (await prepare(client, h, order["items"][0]["product_id"], 0)).json()["code"] == code


async def test_unverified_invalid_and_cross_session(client, aconn, order):
    pid = order["items"][0]["product_id"]
    assert (await prepare(client, {}, pid, 0)).status_code == 401
    h = await open_session(client)
    assert (await prepare(client, h, pid, 0)).json()["code"] == "NOT_VERIFIED"
    h = await verified_session(client, aconn, order["id"])
    for product, qty in [
        (9999, 1),
        (pid, -1),
        (pid, 11),
        (pid, True),
        (pid, order["items"][0]["qty"]),
    ]:
        assert (await prepare(client, h, product, qty)).status_code == 422
    p = await prepare(client, h, pid, 0)
    other = await verified_session(client, aconn, order["id"])
    assert (await commit(client, other, p.json()["action_id"])).json()["code"] == "ACTION_NOT_FOUND"


async def test_last_item_and_stock_rechecked(client, aconn, order):
    h = await verified_session(client, aconn, order["id"])
    item = order["items"][0]
    pid = item["product_id"]
    p = await prepare(client, h, pid, item["qty"] + 1)
    await aconn.execute("update products set stock = 0 where id = $1", pid)
    assert (await commit(client, h, p.json()["action_id"])).json()["code"] == "OUT_OF_STOCK"
    await aconn.execute("update orders set items = $2 where id = $1", order["id"], [item])
    assert (await prepare(client, h, pid, 0)).json()["code"] == "LAST_ITEM"


async def test_stale_readback_requires_new_confirmation(client, aconn, order):
    h = await verified_session(client, aconn, order["id"])
    p = await prepare(client, h, order["items"][0]["product_id"], 0)
    await aconn.execute("update orders set total_bdt = total_bdt + 10 where id = $1", order["id"])
    assert (await commit(client, h, p.json()["action_id"])).json()["code"] == "ACTION_STALE"
