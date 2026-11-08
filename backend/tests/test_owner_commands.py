"""An authenticated Telegram owner's commands are bounded, scoped and replay-safe."""

import json
import time

import pytest

from backend.app.config import Settings, get_settings
from backend.app.services import events, owner_commands

OWNER = 123456789
CONFIG = Settings(
    _env_file=None,
    n8n_webhook_secret="test-owner-secret",
    telegram_owner_user_id=OWNER,
    telegram_owner_chat_id=OWNER,
)


@pytest.fixture
def configured(client):
    client.app.dependency_overrides[get_settings] = lambda: CONFIG


def update(**overrides):
    return {
        "update_id": 901,
        "sender_id": OWNER,
        "chat_id": OWNER,
        "text": "/discount all 10",
        **overrides,
    }


async def send(client, body, secret=CONFIG.n8n_webhook_secret, timestamp=None):
    raw = json.dumps(body)
    timestamp = timestamp or int(time.time())
    return await client.post(
        "/integrations/v1/telegram",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-KothaBot-Timestamp": str(timestamp),
            "X-KothaBot-Signature": events.sign(secret, timestamp, raw),
        },
    )


async def test_owner_creates_one_offer_and_one_reply_on_retries(client, aconn, configured):
    first = await send(client, update())
    assert first.status_code == 200 and first.json()["ok"], first.text
    again = await send(client, update(text="/discount all 50"))
    assert again.json()["replayed"] and again.json()["offer_id"] == first.json()["offer_id"]
    assert await aconn.fetchval("select count(*) from shop_offers") == 1
    assert await aconn.fetchval("select percent from shop_offers") == 10
    assert await aconn.fetchval("select count(*) from owner_commands") == 1
    assert (
        await aconn.fetchval("select count(*) from outbound_events where event_type='owner.reply'")
        == 1
    )


@pytest.mark.parametrize(
    "override", [{"sender_id": OWNER + 1}, {"chat_id": OWNER + 1}, {"forwarded": True}]
)
async def test_unknown_sender_wrong_chat_and_forwarded_messages_are_refused(
    client, aconn, configured, override
):
    r = await send(client, update(**override))
    assert r.status_code == 403 and r.json()["code"] == "OWNER_UNAUTHORIZED"
    assert await aconn.fetchval("select count(*) from shop_offers") == 0
    assert await aconn.fetchval("select count(*) from outbound_events") == 0


async def test_unsigned_stale_and_wrong_secret_are_refused(client, aconn, configured):
    assert (await client.post("/integrations/v1/telegram", json=update())).status_code == 401
    assert (await send(client, update(), secret="wrong")).status_code == 401
    assert (await send(client, update(), timestamp=int(time.time()) - 301)).status_code == 401
    assert await aconn.fetchval("select count(*) from owner_commands") == 0


async def test_bad_input_and_missing_owner_configuration(client, configured):
    assert (await send(client, update(update_id="not-a-number"))).status_code == 422
    assert (await send(client, update(text="x" * 1001))).status_code == 422
    assert (await send(client, update(extra="admin"))).status_code == 422
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, n8n_webhook_secret=CONFIG.n8n_webhook_secret
    )
    assert (await send(client, update())).status_code == 503


async def test_create_list_stop_and_wrong_state_via_owner_channel(client, aconn, configured):
    created = (await send(client, update(text="/free_delivery 3"))).json()
    assert created["ok"]
    shown = (await send(client, update(update_id=902, text="/offers"))).json()
    assert created["offer_id"] in shown["text"]
    stopped = (
        await send(client, update(update_id=903, text="/stop " + created["offer_id"]))
    ).json()
    assert stopped["ok"]
    again = (await send(client, update(update_id=904, text="/stop " + created["offer_id"]))).json()
    assert not again["ok"] and again["code"] == "OFFER_INACTIVE"


async def status_of(aconn, oid):
    return await aconn.fetchval("select status::text from orders where id=$1", oid)


async def pending_cod(aconn):
    return await aconn.fetchval(
        "select id from orders where status='pending_cod' and payment_method='cod' "
        "order by id limit 1"
    )


async def decision_events(aconn):
    return await aconn.fetch(
        "select dedupe_key, payload from outbound_events where event_type='order.decided'"
    )


async def test_call_command_never_confirms_or_claims_a_call_without_provider(
    client, aconn, configured
):
    oid = await pending_cod(aconn)
    result = (await send(client, update(text=f"/call {oid}"))).json()
    assert result["code"] == "CALLING_NOT_CONFIGURED" and not result["ok"]
    assert await status_of(aconn, oid) == "pending_cod"
    shipped = await aconn.fetchval("select id from orders where status='shipped' limit 1")
    bad = (await send(client, update(update_id=902, text=f"/call {shipped}"))).json()
    assert bad["code"] == "INVALID_INPUT"


async def test_owner_confirms_a_pending_cod_order_and_the_customer_is_emailed(
    client, aconn, configured
):
    oid = await pending_cod(aconn)
    result = (await send(client, update(text=f"/confirm {oid}"))).json()
    assert result["ok"] and result["changed"], result
    assert await status_of(aconn, oid) == "confirmed"
    event = await aconn.fetchrow(
        "select actor_type::text, actor_id, after from order_events where order_id=$1 "
        "order by id desc limit 1",
        oid,
    )
    assert event["actor_type"] == "admin" and event["actor_id"] == f"telegram:{OWNER}"
    [queued] = await decision_events(aconn)
    assert queued["payload"]["decision"] == "confirmed" and queued["payload"]["order_id"] == oid
    assert "email" not in queued["payload"] and "to_email" not in queued["payload"]
    # The same decision again changes nothing and sends nothing new.
    again = (await send(client, update(update_id=902, text=f"confirm {oid}"))).json()
    assert again["ok"] and not again["changed"]
    assert len(await decision_events(aconn)) == 1


async def test_owner_rejects_with_a_reason_and_reserved_stock_returns(client, aconn, configured):
    oid = await pending_cod(aconn)
    await aconn.execute("update orders set checkout_key = gen_random_uuid() where id=$1", oid)
    item = (await aconn.fetchval("select items from orders where id=$1", oid))[0]
    stock = await aconn.fetchval("select stock from products where id=$1", item["product_id"])
    text = f"/reject {oid} stock নেই, call 01712345678"
    result = (await send(client, update(text=text))).json()
    assert result["ok"] and result["changed"], result
    assert await status_of(aconn, oid) == "cancelled"
    after = await aconn.fetchval("select stock from products where id=$1", item["product_id"])
    assert after == stock + item["qty"]
    [queued] = await decision_events(aconn)
    assert queued["payload"]["decision"] == "rejected"
    assert "stock নেই" in queued["payload"]["reason"]
    assert "01712345678" not in queued["payload"]["reason"]  # rule 4


async def test_replying_ok_to_the_order_alert_confirms_that_order(client, aconn, configured):
    oid = await pending_cod(aconn)
    result = (await send(client, update(text="ok", reply_order_id=oid))).json()
    assert result["ok"] and result["order_id"] == oid
    assert await status_of(aconn, oid) == "confirmed"


@pytest.mark.parametrize("status", ["shipped", "confirmed", "delivered"])
async def test_only_pending_cod_orders_can_be_decided(client, aconn, configured, status):
    oid = await aconn.fetchval(
        "select id from orders where status=$1::order_status limit 1", status
    )
    if oid is None:
        pytest.skip(f"no seeded {status} order")
    result = (await send(client, update(text=f"/reject {oid}"))).json()
    assert not result["ok"] and result["code"] == "INVALID_INPUT"
    assert await status_of(aconn, oid) == status
    assert await decision_events(aconn) == []


@pytest.mark.parametrize(
    "text",
    [
        "/confirm DB-10241 DB-10240",
        "confirm koro na DB-10241",
        "DB-10241 confirm na reject",
        "/confirm DB-99999",
    ],
)
async def test_unclear_or_unknown_decisions_change_nothing(client, aconn, configured, text):
    before = await aconn.fetch("select id, status::text from orders order by id")
    result = (await send(client, update(text=text))).json()
    assert not result["ok"] and result["code"] == "INVALID_INPUT"
    assert await aconn.fetch("select id, status::text from orders order by id") == before
    assert await decision_events(aconn) == []


async def test_one_tap_commands_confirm_and_reject_with_optional_reason(client, aconn, configured):
    oid = await pending_cod(aconn)
    number = oid.removeprefix("DB-")
    result = (await send(client, update(text=f"/confirm_{number}@KothaAIBot"))).json()
    assert result["ok"] and result["changed"] and result["order_id"] == oid, result
    assert await status_of(aconn, oid) == "confirmed"

    other = await pending_cod(aconn)  # the next pending order, now that oid is confirmed
    assert other and other != oid
    text = f"/reject_{other.removeprefix('DB-')} stock শেষ"
    result = (await send(client, update(update_id=902, text=text))).json()
    assert result["ok"] and result["changed"], result
    assert await status_of(aconn, other) == "cancelled"
    reasons = [e["payload"].get("reason") for e in await decision_events(aconn)]
    assert "stock শেষ" in reasons


@pytest.mark.parametrize(
    ("text", "expanded"),
    [
        ("/confirm_10252", "/confirm DB-10252"),
        ("/reject_db10252 out of stock", "/reject DB-10252 out of stock"),
        ("/CALL_10252@KothaAIBot", "/call DB-10252"),
        ("/confirm_1025", "/confirm_1025"),  # not an order number: left alone, then refused
        ("/discount all 10", "/discount all 10"),
    ],
)
def test_tap_commands_expand_to_the_typed_form(text, expanded):
    assert owner_commands.expand_tap(text) == expanded


async def test_bare_confirm_lists_pending_orders_and_changes_nothing(client, aconn, configured):
    oid = await aconn.fetchval(
        "select id from orders where status='pending_cod' and payment_method='cod' "
        "order by created_at desc, id desc limit 1"
    )
    before = await aconn.fetch("select id, status::text from orders order by id")
    result = (await send(client, update(text="/confirm"))).json()
    assert result["ok"], result
    assert f"/confirm_{oid.removeprefix('DB-')}" in result["text"]
    assert f"/reject_{oid.removeprefix('DB-')}" in result["text"]
    assert await aconn.fetch("select id, status::text from orders order by id") == before
    assert await decision_events(aconn) == []


async def test_other_senders_cannot_confirm_orders(client, aconn, configured):
    oid = await pending_cod(aconn)
    r = await send(client, update(sender_id=OWNER + 1, text=f"/confirm {oid}"))
    assert r.status_code == 403
    assert await status_of(aconn, oid) == "pending_cod"


def test_offer_messages_with_ok_are_not_order_decisions():
    assert owner_commands.parse_decision("ok sob product e 10% discount dao", None) is None
    assert owner_commands.parse_decision("/discount all 10", None) is None
    assert owner_commands.parse_decision("ok", "DB-10241") == ("confirmed", "DB-10241", None)


async def offer(client, update_id, text):
    return (await send(client, update(update_id=update_id, text=text))).json()


async def live_offers(aconn):
    return await aconn.fetch(
        "select type, percent, all_products, product_ids from shop_offers "
        "where active order by percent nulls last"
    )


@pytest.mark.parametrize("text", ["/stop all", "সব ছাড় বন্ধ করো", "discount sorao"])
async def test_owner_stops_all_discounts_by_plain_words(client, aconn, configured, text):
    assert (await offer(client, 801, "/discount all 10"))["ok"]
    assert (await offer(client, 802, "/discount 3 20"))["ok"]
    result = await offer(client, 803, text)
    assert result["ok"] and len(result["stopped"]) == 2, result
    assert await live_offers(aconn) == []


async def test_owner_stops_one_products_offer_and_is_told_what_remains(client, aconn, configured):
    name = await aconn.fetchval("select name_en from products where id=3")
    assert (await offer(client, 801, "/discount all 10"))["ok"]
    assert (await offer(client, 802, "/discount 3 20"))["ok"]
    result = await offer(client, 803, f"{name} er discount sorao")
    assert result["ok"] and len(result["stopped"]) == 1
    assert "এখনো চালু" in result["text"]
    remaining = await live_offers(aconn)
    assert [(r["percent"], r["all_products"]) for r in remaining] == [(10, True)]


async def test_stop_by_product_number_and_free_delivery_only(client, aconn, configured):
    assert (await offer(client, 801, "/discount 3 20"))["ok"]
    assert (await offer(client, 802, "/free_delivery all"))["ok"]
    assert (await offer(client, 803, "free delivery bondho"))["ok"]
    assert [r["type"] for r in await live_offers(aconn)] == ["discount"]
    assert (await offer(client, 804, "/stop 3"))["ok"]
    assert await live_offers(aconn) == []


async def test_stop_with_nothing_matching_or_nothing_named_is_refused(client, aconn, configured):
    assert (await offer(client, 801, "/discount all 10"))["ok"]
    nothing = await offer(client, 802, "/stop 3")
    assert not nothing["ok"] and "সব ছাড় বন্ধ" in nothing["text"]
    vague = await offer(client, 803, "/stop")
    assert not vague["ok"]
    assert len(await live_offers(aconn)) == 1


async def test_owner_can_read_safe_local_calling_status(client, aconn, configured):
    settings = CONFIG.model_copy(
        update={
            "calling_provider": "twilio",
            "twilio_auth_token": "private-token",
            "twilio_sip_password": "private-password",
        }
    )
    client.app.dependency_overrides[get_settings] = lambda: settings
    result = (await send(client, update(text="/calling_status"))).json()
    assert result["ok"] and "TWILIO_ACCOUNT_SID" in result["text"]
    assert "private-token" not in result["text"] and "private-password" not in result["text"]
    assert await aconn.fetchval("select count(*) from shop_offers") == 0


@pytest.mark.parametrize(
    "text,percent,all_products,ids",
    [
        ("/discount all 10", 10, True, []),
        ("sob product e flat 15% offer dao", 15, True, []),
        ("সব পণ্যে ২০% ছাড় দাও", 20, True, []),
        ("T-shirt e 12% discount dao", 12, False, [3]),
        ("/discount 3,10 15 for 24h", 15, False, [3, 10]),
    ],
)
def test_commands_and_bangla_banglish_offers(text, percent, all_products, ids):
    products = [
        {"id": 3, "name_en": "Men's T-Shirt", "name_bn": "পুরুষদের টি-শার্ট"},
        {"id": 10, "name_en": "Bluetooth Earbuds", "name_bn": "ব্লুটুথ ইয়ারবাড"},
    ]
    parsed = owner_commands.parse_offer(text, products)
    assert (parsed.percent, parsed.all_products, parsed.product_ids) == (percent, all_products, ids)


@pytest.mark.parametrize(
    "text",
    [
        "all 101%",
        "all 10% dio na",
        "all 10% free delivery",
        "shirt 10%",
        "/discount 3",
        "/discount 3,10",
        "/discount all -10",
        "all -10%",
        "all 10.5%",
        "all 10% 20%",
    ],
)
def test_invalid_ambiguous_and_negated_offers_do_not_run(text):
    products = [
        {"id": 3, "name_en": "T-Shirt", "name_bn": "টি-শার্ট"},
        {"id": 9, "name_en": "Polo Shirt", "name_bn": "পোলো শার্ট"},
    ]
    with pytest.raises(owner_commands.CommandInputError):
        owner_commands.parse_offer(text, products)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("DB-10241 confirm koro", ("confirmed", "DB-10241", None)),
        ("DB-10241 বাতিল করো", ("rejected", "DB-10241", None)),
        ("/reject DB-10241 call করে পাওয়া যায়নি", ("rejected", "DB-10241", "call করে পাওয়া যায়নি")),
        ("কনফার্ম DB-10241", ("confirmed", "DB-10241", None)),
    ],
)
def test_order_decisions_in_plain_bangla_and_banglish(text, expected):
    assert owner_commands.parse_decision(text, None) == expected


async def test_decision_email_gets_the_customer_address_only_at_delivery(aconn):
    from backend.app.services.postprocess import enrich_for_delivery

    oid = await pending_cod(aconn)
    email = await aconn.fetchval(
        "select c.email from orders o join customers c on c.id=o.customer_id where o.id=$1", oid
    )
    data = {"order_id": oid, "decision": "confirmed", "total_bdt": 100, "reason": None}
    enriched = await enrich_for_delivery(aconn, "order.decided", data)
    assert enriched["to_email"] == email and enriched["decision"] == "confirmed"
