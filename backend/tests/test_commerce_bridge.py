"""A lost bridge ACK must never repeat an owner's catalog mutation."""

import json

import httpx
import pytest

from backend.app.config import Settings
from backend.app.models.errors import ToolError
from backend.app.services import commerce, events

CONFIG = Settings(
    _env_file=None,
    n8n_webhook_url="https://n8n.example/webhook",
    n8n_webhook_secret="test-bridge",
    telegram_owner_user_id=123,
    telegram_owner_chat_id=123,
)
UPDATE = {"update_id": 101, "sender_id": 123, "chat_id": 123, "text": "/discount all 15"}


async def test_ack_failure_then_retry_does_not_repeat_offer_or_reply(factory, aconn):
    requests = []

    def bridge(request):
        body = request.content.decode()
        assert events.verify(
            CONFIG.n8n_webhook_secret,
            int(request.headers["X-KothaBot-Timestamp"]),
            body,
            request.headers["X-KothaBot-Signature"],
        )
        requests.append(request.url.path)
        if request.url.path.endswith("owner-poll"):
            return httpx.Response(200, json={"updates": [UPDATE]})
        assert json.loads(body)["data"] == {"update_id": 101}
        return httpx.Response(503 if len(requests) == 2 else 200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(bridge)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await commerce.poll_owner(factory, client, CONFIG)
        assert await aconn.fetchval("select count(*) from shop_offers") == 1
        assert await commerce.poll_owner(factory, client, CONFIG) == 1
    assert await aconn.fetchval("select count(*) from shop_offers") == 1
    assert await aconn.fetchval("select count(*) from owner_commands") == 1
    assert (
        await aconn.fetchval("select count(*) from outbound_events where event_type='owner.reply'")
        == 1
    )


@pytest.mark.parametrize("updates", [None, [UPDATE] * 11, [UPDATE, {**UPDATE, "text": 3}]])
async def test_invalid_batch_is_rejected_before_any_mutation(factory, aconn, updates):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"updates": updates}))
    ) as client:
        with pytest.raises(ValueError):
            await commerce.poll_owner(factory, client, CONFIG)
    assert await aconn.fetchval("select count(*) from shop_offers") == 0


async def test_empty_queue_and_wrong_owner_do_not_ack_or_mutate(factory, aconn):
    seen = []

    def bridge(request):
        seen.append(request)
        return httpx.Response(200, json={"updates": [{**UPDATE, "sender_id": 999}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(bridge)) as client:
        with pytest.raises(ToolError) as exc:
            await commerce.poll_owner(factory, client, CONFIG)
        assert exc.value.code == "OWNER_UNAUTHORIZED"
    assert len(seen) == 1
    assert await aconn.fetchval("select count(*) from shop_offers") == 0
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"updates": []}))
    ) as client:
        assert await commerce.poll_owner(factory, client, CONFIG) == 0


async def test_commerce_outbox_does_not_claim_unrelated_emails(factory, aconn):
    await events.enqueue(aconn, "conversation.summary", "test-summary", {"summary": "test"})
    await events.enqueue(aconn, "owner.reply", "test-reply", {"text": "Offer activated"})
    sent = []

    def receiver(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(receiver)) as client:
        assert (
            await events.deliver_due(factory, client, CONFIG, event_types=commerce.COMMERCE_EVENTS)
            == 1
        )
    assert [e["type"] for e in sent] == ["owner.reply"]
    assert (
        await aconn.fetchval("select status from outbound_events where dedupe_key='test-summary'")
        == "pending"
    )


async def test_owner_decision_email_is_sent_by_the_commerce_loop_with_the_address(factory, aconn):
    """The local launcher runs only commerce jobs; the customer must still get the email."""
    from backend.app.services import order_decisions
    from backend.app.services.postprocess import enrich_for_delivery

    oid = await aconn.fetchval(
        "select id from orders where status='pending_cod' and payment_method='cod' limit 1"
    )
    _reply, changed = await order_decisions.decide(aconn, oid, "confirmed", "telegram:123")
    assert changed
    sent = []

    def receiver(request):
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(receiver)) as client:
        await events.deliver_due(
            factory,
            client,
            CONFIG,
            enrich=enrich_for_delivery,
            event_types=commerce.COMMERCE_EVENTS,
        )
    [(path, body)] = sent
    assert path.endswith("/kothabot-order-decision")
    assert body["data"]["order_id"] == oid and body["data"]["decision"] == "confirmed"
    assert "@" in body["data"]["to_email"]
