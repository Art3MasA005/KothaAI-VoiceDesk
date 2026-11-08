"""Order notifications are atomic with checkout and include PII only at owner delivery time."""

import json

from test_shop import as_, checkout, shoppers, signed_up  # noqa: F401

from backend.app.services.postprocess import enrich_for_delivery


async def test_checkout_queues_one_notification_without_contact_details(client, aconn):
    await signed_up(client)
    first = await checkout(client, key="notify-test-1", items=[{"product_id": 3, "qty": 2}])
    again = await checkout(client, key="notify-test-1", items=[{"product_id": 3, "qty": 2}])
    assert first.status_code == again.status_code == 200
    oid = first.json()["order"]["id"]
    rows = await aconn.fetch("select payload from outbound_events where event_type='order.placed'")
    assert [r["payload"] for r in rows] == [{"order_id": oid}]
    data = await enrich_for_delivery(aconn, "order.placed", rows[0]["payload"])
    assert data["name"] == "Alice" and data["phone"] == "01911222333"
    assert data["address"] == "House 1, Road 2, Dhanmondi"
    assert data["items"][0]["qty"] == 2
    assert "T-Shirt" in data["message"] and data["phone"] in data["message"]
    assert data["address"] in data["message"]
    # One-tap Telegram commands, and the "Order:" line the n8n inbox reads replies from.
    number = oid.removeprefix("DB-")
    assert f"/confirm_{number}\n" in data["message"] and f"/reject_{number}\n" in data["message"]
    assert data["message"].startswith(f"New Deshi Bazar order\nOrder: {oid}\n")
    assert "01911222333" not in json.dumps(rows[0]["payload"])


async def test_failed_or_unauthorized_checkout_queues_nothing(client, aconn):
    assert (await client.post("/shop/v1/orders", json={})).status_code == 401
    await signed_up(client)
    await aconn.execute("update products set stock=0 where id=3")
    r = await checkout(client, items=[{"product_id": 3, "qty": 1}])
    assert r.status_code == 409
    assert await aconn.fetchval("select count(*) from outbound_events") == 0


async def test_deleted_or_unknown_order_is_not_sent(aconn):
    assert await enrich_for_delivery(aconn, "order.placed", {"order_id": "DB-99999"}) is None
