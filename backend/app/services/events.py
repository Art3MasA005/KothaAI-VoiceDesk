"""Signed events to n8n (PRD S12, CLAUDE.md rule 17).

Two ways out, both signed the same way:
- `enqueue` + `deliver_due`: durable events after a conversation ends (summary email, handoff
  alert). Written to `outbound_events` with the thing they describe, sent by the background
  loop, retried with backoff. Nothing on the live path waits for them.
- `post_signed`: one direct call, used only for the OTP email, where the customer is waiting for
  the code and it must not be stored anywhere.

Signature: `X-KothaBot-Signature: v1=<hex>`, an HMAC-SHA256 with N8N_WEBHOOK_SECRET over
`<timestamp>.<body>`, where body is canonical JSON (sorted keys, no spaces) and is exactly what is
sent. `X-KothaBot-Timestamp` is in the signed string so n8n can refuse old, replayed requests.
The matching verifier for n8n is in n8n/README.md and is tested against this code.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any

import asyncpg
import httpx

from backend.app.config import Settings

logger = logging.getLogger("kothabot.events")

# Seconds before the next try after the 1st, 2nd... failure; after the last one the event fails.
BACKOFF_SECONDS = (5, 30, 120, 600, 3600)
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
SEND_TIMEOUT = 10.0
# A claimed event is invisible to other workers this long, so two loops never send it twice.
CLAIM_LEASE_SECONDS = 60
MAX_SKEW_SECONDS = 300

# Event type -> n8n webhook path under N8N_WEBHOOK_URL (one small workflow each; n8n/README.md).
PATHS = {
    "otp.requested": "kothabot-otp",
    "conversation.summary": "kothabot-summary",
    "handoff.created": "kothabot-handoff",
    "approval.decided": "kothabot-approval",
    "order.placed": "kothabot-order",
    "order.decided": "kothabot-order-decision",
    "owner.reply": "kothabot-owner-reply",
}


class EventDeliveryError(Exception):
    pass


def canonical_json(body: dict[str, Any]) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign(secret: str, timestamp: int, body: str) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256)
    return f"v1={digest.hexdigest()}"


def verify(
    secret: str, timestamp: int, body: str, signature: str, now: float | None = None
) -> bool:
    """What n8n does on receipt; here for tests and for any future inbound webhook."""
    if abs((now if now is not None else time.time()) - timestamp) > MAX_SKEW_SECONDS:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


def configured(settings: Settings) -> bool:
    return bool(settings.n8n_webhook_url and settings.n8n_webhook_secret)


def webhook_url(settings: Settings, event_type: str) -> str:
    return f"{settings.n8n_webhook_url.rstrip('/')}/{PATHS[event_type]}"


def envelope(event_type: str, event_id: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"event_id": event_id, "type": event_type, "data": data}


async def post_signed(
    client: httpx.AsyncClient,
    settings: Settings,
    event_type: str,
    event_id: str,
    data: dict[str, Any],
    wait: float = SEND_TIMEOUT,
) -> None:
    """Send one signed event; any failure raises EventDeliveryError (never the secret or body)."""
    if not configured(settings):
        raise EventDeliveryError("n8n is not configured")
    body = canonical_json(envelope(event_type, event_id, data))
    timestamp = int(time.time())
    try:
        response = await client.post(
            webhook_url(settings, event_type),
            content=body.encode(),
            headers={
                "Content-Type": "application/json",
                "X-KothaBot-Event-Id": event_id,
                "X-KothaBot-Timestamp": str(timestamp),
                "X-KothaBot-Signature": sign(settings.n8n_webhook_secret, timestamp, body),
            },
            timeout=wait,
        )
    except httpx.HTTPError as exc:
        raise EventDeliveryError(type(exc).__name__) from exc
    if response.status_code >= 300:
        raise EventDeliveryError(f"HTTP {response.status_code}")


# --- the durable queue ----------------------------------------------------------------------


async def enqueue(
    conn: asyncpg.Connection, event_type: str, dedupe_key: str, payload: dict[str, Any]
) -> bool:
    """Queue an event; False when the same fact was already queued."""
    if event_type not in PATHS:
        raise ValueError(f"unknown event type {event_type}")
    row = await conn.fetchval(
        "insert into outbound_events (event_type, dedupe_key, payload) values ($1, $2, $3) "
        "on conflict (event_type, dedupe_key) do nothing returning id",
        event_type,
        dedupe_key,
        payload,
    )
    return row is not None


async def _claim_due(
    conn: asyncpg.Connection, limit: int, event_types: tuple[str, ...] | None = None
) -> list[asyncpg.Record]:
    return await conn.fetch(
        "update outbound_events set next_attempt_at = now() + $2::interval "
        "where id in (select id from outbound_events where status = 'pending' "
        "and next_attempt_at <= now() and ($3::text[] is null or event_type=any($3)) "
        "order by id limit $1 for update skip locked) "
        "returning id, event_id::text, event_type, payload, attempts",
        limit,
        timedelta(seconds=CLAIM_LEASE_SECONDS),
        list(event_types) if event_types is not None else None,
    )


async def _record(conn: asyncpg.Connection, row: asyncpg.Record, error: str | None) -> None:
    if error is None:
        await conn.execute(
            "update outbound_events set status = 'sent', sent_at = now(), "
            "attempts = attempts + 1, last_error = null where id = $1",
            row["id"],
        )
        return
    attempts = row["attempts"] + 1
    if attempts >= MAX_ATTEMPTS:
        await conn.execute(
            "update outbound_events set status = 'failed', attempts = $2, last_error = $3 "
            "where id = $1",
            row["id"],
            attempts,
            error,
        )
        logger.error("event %s gave up after %d attempts: %s", row["event_id"], attempts, error)
        return
    await conn.execute(
        "update outbound_events set attempts = $2, last_error = $3, "
        "next_attempt_at = now() + $4::interval where id = $1",
        row["id"],
        attempts,
        error,
        timedelta(seconds=BACKOFF_SECONDS[attempts - 1]),
    )


ConnFactory = Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]
# Adds delivery-time fields (the recipient's email) that are never stored in the queue.
Enricher = Callable[[asyncpg.Connection, str, dict[str, Any]], Any]


async def deliver_due(
    conn_factory: ConnFactory,
    client: httpx.AsyncClient,
    settings: Settings,
    enrich: Enricher | None = None,
    limit: int = 10,
    event_types: tuple[str, ...] | None = None,
) -> int:
    """Send every event that is due. Returns how many were delivered."""
    if not configured(settings):
        return 0
    async with conn_factory() as conn:
        rows = await _claim_due(conn, limit, event_types)
    delivered = 0
    for row in rows:
        error: str | None = None
        try:
            data = dict(row["payload"])
            if enrich is not None:
                async with conn_factory() as conn:
                    data = await enrich(conn, row["event_type"], data)
            if data is None:  # nobody to send it to (no email on file): done, not failed
                pass
            else:
                await post_signed(client, settings, row["event_type"], row["event_id"], data)
        except EventDeliveryError as exc:
            error = str(exc)
        except Exception as exc:  # a bug in one event must not stall the others
            error = f"{type(exc).__name__}"
            logger.exception("event %s could not be prepared", row["event_id"])
        async with conn_factory() as conn:
            await _record(conn, row, error)
        delivered += error is None
    return delivered
