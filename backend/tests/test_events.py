"""Signed events to n8n and the durable queue behind them (PRD S12, rule 17)."""

import json

import httpx
import pytest

from backend.app.config import Settings
from backend.app.services import events

SECRET = "n8n-test-secret"
SETTINGS = Settings(
    _env_file=None, n8n_webhook_url="https://n8n.example/webhook/", n8n_webhook_secret=SECRET
)


class Receiver:
    """A stand-in for n8n: records requests, verifies the signature like the workflow does."""

    def __init__(self, status: int = 200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json={"ok": True})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


async def status_of(aconn, event_type="conversation.summary"):
    return await aconn.fetchrow(
        "select status, attempts, last_error, sent_at, next_attempt_at > now() as later "
        "from outbound_events where event_type = $1",
        event_type,
    )


# --- signing ----------------------------------------------------------------------------------


def test_signature_covers_timestamp_and_body_and_expires():
    body = events.canonical_json({"b": 1, "a": "বাংলা"})
    assert body == '{"a":"বাংলা","b":1}'  # sorted, compact, real unicode
    sig = events.sign(SECRET, 1000, body)
    assert events.verify(SECRET, 1000, body, sig, now=1100)
    assert not events.verify(SECRET, 1000, body + " ", sig, now=1100)  # body tampered
    assert not events.verify(SECRET, 1001, body, sig, now=1100)  # timestamp tampered
    assert not events.verify("other", 1000, body, sig, now=1100)  # wrong key
    assert not events.verify(SECRET, 1000, body, sig, now=1000 + 301)  # replay window


async def test_post_signed_sends_a_verifiable_request():
    receiver = Receiver()
    async with receiver.client() as client:
        await events.post_signed(client, SETTINGS, "otp.requested", "e-1", {"code": "123456"})
    (request,) = receiver.requests
    assert str(request.url) == "https://n8n.example/webhook/kothabot-otp"
    body = request.content.decode()
    assert events.verify(
        SECRET,
        int(request.headers["x-kothabot-timestamp"]),
        body,
        request.headers["x-kothabot-signature"],
    )
    assert json.loads(body) == {
        "event_id": "e-1",
        "type": "otp.requested",
        "data": {"code": "123456"},
    }
    assert request.headers["x-kothabot-event-id"] == "e-1"


@pytest.mark.parametrize("status", [401, 500])
async def test_post_signed_reports_failures_without_leaking_the_body(status):
    async with Receiver(status).client() as client:
        with pytest.raises(events.EventDeliveryError, match=f"HTTP {status}") as err:
            await events.post_signed(client, SETTINGS, "otp.requested", "e", {"code": "654321"})
    assert "654321" not in str(err.value)


async def test_post_signed_refuses_when_n8n_is_not_configured():
    async with Receiver().client() as client:
        with pytest.raises(events.EventDeliveryError, match="not configured"):
            await events.post_signed(client, Settings(_env_file=None), "otp.requested", "e", {})


# --- the queue --------------------------------------------------------------------------------


async def test_enqueue_is_idempotent(aconn):
    assert await events.enqueue(aconn, "conversation.summary", "s1", {"x": 1})
    assert not await events.enqueue(aconn, "conversation.summary", "s1", {"x": 2})
    assert await aconn.fetchval("select count(*) from outbound_events") == 1
    with pytest.raises(ValueError):
        await events.enqueue(aconn, "made.up", "k", {})


async def test_a_due_event_is_delivered_once(aconn, factory):
    await events.enqueue(aconn, "handoff.created", "t1", {"ticket_id": 1})
    receiver = Receiver()
    async with receiver.client() as client:
        assert await events.deliver_due(factory, client, SETTINGS) == 1
        assert await events.deliver_due(factory, client, SETTINGS) == 0  # already sent
    assert len(receiver.requests) == 1
    row = await status_of(aconn, "handoff.created")
    assert row["status"] == "sent" and row["sent_at"] is not None and row["attempts"] == 1


async def test_a_failing_event_is_retried_later_then_given_up(aconn, factory):
    await events.enqueue(aconn, "conversation.summary", "s1", {"x": 1})
    async with Receiver(500).client() as client:
        assert await events.deliver_due(factory, client, SETTINGS) == 0
        row = await status_of(aconn)
        assert (row["status"], row["attempts"], row["later"]) == ("pending", 1, True)
        assert row["last_error"] == "HTTP 500"
        assert await events.deliver_due(factory, client, SETTINGS) == 0  # not due yet: untouched
        assert (await status_of(aconn))["attempts"] == 1
        for _ in range(events.MAX_ATTEMPTS):  # force it due each round
            await aconn.execute("update outbound_events set next_attempt_at = now()")
            await events.deliver_due(factory, client, SETTINGS)
    row = await status_of(aconn)
    assert row["status"] == "failed" and row["attempts"] == events.MAX_ATTEMPTS


async def test_events_recover_once_n8n_is_back(aconn, factory):
    await events.enqueue(aconn, "conversation.summary", "s1", {"x": 1})
    async with Receiver(503).client() as down:
        await events.deliver_due(factory, down, SETTINGS)
    await aconn.execute("update outbound_events set next_attempt_at = now()")
    async with Receiver().client() as up:
        assert await events.deliver_due(factory, up, SETTINGS) == 1
    assert (await status_of(aconn))["status"] == "sent"


async def test_nothing_is_sent_or_claimed_when_n8n_is_not_configured(aconn, factory):
    await events.enqueue(aconn, "conversation.summary", "s1", {"x": 1})
    receiver = Receiver()
    async with receiver.client() as client:
        assert await events.deliver_due(factory, client, Settings(_env_file=None)) == 0
    assert not receiver.requests
    assert (await status_of(aconn))["status"] == "pending"


async def test_enrichment_adds_fields_at_delivery_and_none_means_nobody_to_tell(aconn, factory):
    await events.enqueue(aconn, "conversation.summary", "with", {"order_id": "A"})
    await events.enqueue(aconn, "conversation.summary", "without", {"order_id": "B"})

    async def enrich(_conn, _type, data):
        return None if data["order_id"] == "B" else {**data, "to_email": "x@example.com"}

    receiver = Receiver()
    async with receiver.client() as client:
        assert await events.deliver_due(factory, client, SETTINGS, enrich=enrich) == 2
    (request,) = receiver.requests  # only "with" went out
    assert json.loads(request.content)["data"]["to_email"] == "x@example.com"
    stored = await aconn.fetchval(
        "select payload::text from outbound_events where dedupe_key='with'"
    )
    assert "x@example.com" not in stored  # the address is never stored in the queue
    assert await aconn.fetchval("select count(*) from outbound_events where status='sent'") == 2


async def test_a_broken_enricher_fails_that_event_only(aconn, factory):
    await events.enqueue(aconn, "conversation.summary", "bad", {"order_id": "A"})
    await events.enqueue(aconn, "conversation.summary", "good", {"order_id": "B"})

    async def enrich(_conn, _type, data):
        if data["order_id"] == "A":
            raise RuntimeError("boom")
        return data

    async with Receiver().client() as client:
        assert await events.deliver_due(factory, client, SETTINGS, enrich=enrich) == 1
    rows = {
        r["dedupe_key"]: r["status"]
        for r in await aconn.fetch("select dedupe_key, status from outbound_events")
    }
    assert rows == {"bad": "pending", "good": "sent"}


async def test_browser_roles_cannot_read_the_queue(migrated_db):
    import psycopg

    with psycopg.connect(migrated_db) as c:
        grants = c.execute(
            "select count(*) from information_schema.role_table_grants "
            "where table_name = 'outbound_events' and grantee in ('anon', 'authenticated')"
        ).fetchone()[0]
        assert grants == 0


# --- OTP email: sent directly, never queued -----------------------------------------------------


async def test_otp_goes_straight_to_n8n_signed_and_is_never_stored(aconn):
    from backend.app.services.otp_delivery import N8nSender

    receiver = Receiver()
    async with receiver.client() as client:
        await N8nSender(SETTINGS, client).send(
            email="a@example.com", order_id="DB-1", code="123456"
        )
    (request,) = receiver.requests
    assert str(request.url).endswith("/kothabot-otp")
    sent = json.loads(request.content)["data"]
    assert sent == {
        "to_email": "a@example.com",
        "order_id": "DB-1",
        "code": "123456",
        "valid_minutes": 5,
    }
    assert events.verify(
        SECRET,
        int(request.headers["x-kothabot-timestamp"]),
        request.content.decode(),
        request.headers["x-kothabot-signature"],
    )
    assert await aconn.fetchval("select count(*) from outbound_events") == 0


@pytest.mark.parametrize("status", [401, 500])
async def test_a_failed_otp_send_raises_without_leaking_the_code(status):
    from backend.app.services.otp_delivery import N8nSender, OtpDeliveryError

    async with Receiver(status).client() as client:
        with pytest.raises(OtpDeliveryError) as err:
            await N8nSender(SETTINGS, client).send(
                email="a@example.com", order_id="DB-1", code="654321"
            )
    assert "654321" not in str(err.value) and "a@example.com" not in str(err.value)


def test_sender_selection():
    from backend.app.services.otp_delivery import (
        DevConsoleSender,
        N8nSender,
        NotConfiguredSender,
        sender_for,
    )

    assert isinstance(sender_for(SETTINGS.model_copy(update={"otp_delivery": "n8n"})), N8nSender)
    assert isinstance(sender_for(Settings(_env_file=None)), NotConfiguredSender)  # n8n unset
    assert isinstance(
        sender_for(Settings(_env_file=None, otp_delivery="dev_console")), DevConsoleSender
    )
