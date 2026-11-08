"""Owner commerce bridge: outbound HTTPS works even when the shop runs on localhost."""

import asyncio
import logging
import time

import httpx
from pydantic import TypeAdapter

from backend.app.config import Settings
from backend.app.db import ConnFactory
from backend.app.models.commerce import OwnerUpdate
from backend.app.services.events import canonical_json, configured, deliver_due, sign
from backend.app.services.owner_commands import handle_update
from backend.app.services.postprocess import enrich_for_delivery

logger = logging.getLogger("kothabot.commerce")
COMMERCE_EVENTS = ("order.placed", "owner.reply", "order.decided")
UPDATES = TypeAdapter(list[OwnerUpdate])


async def _request(client: httpx.AsyncClient, settings: Settings, path: str, data: dict):
    body = canonical_json({"type": path, "data": data})
    timestamp = int(time.time())
    response = await client.post(
        f"{settings.n8n_webhook_url.rstrip('/')}/{path}",
        content=body.encode(),
        headers={
            "Content-Type": "application/json",
            "X-KothaBot-Timestamp": str(timestamp),
            "X-KothaBot-Signature": sign(settings.n8n_webhook_secret, timestamp, body),
        },
        timeout=15,
    )
    response.raise_for_status()
    return response


async def poll_owner(
    conn_factory: ConnFactory, client: httpx.AsyncClient, settings: Settings
) -> int:
    if not configured(settings) or not (
        settings.telegram_owner_user_id and settings.telegram_owner_chat_id
    ):
        return 0
    response = await _request(client, settings, "kothabot-owner-poll", {})
    # Validate the complete bounded batch before executing any command. n8n's empty inbox
    # must be an explicit array, never a default webhook acknowledgement.
    if len(response.content) > 100_000:
        raise ValueError("owner inbox response too large")
    data = response.json()
    if not isinstance(data, dict) or set(data) != {"updates"}:
        raise ValueError("invalid owner inbox response")
    if not isinstance(data["updates"], list) or len(data["updates"]) > 10:
        raise ValueError("invalid owner inbox batch")
    updates = UPDATES.validate_python(data["updates"])
    completed = 0
    for update in updates:
        async with conn_factory() as conn:
            await handle_update(conn, settings, update)
        # Only ACK after the transaction commits. If ACK is lost, the next poll replays the
        # stored result and cannot create another offer/reply.
        await _request(client, settings, "kothabot-owner-ack", {"update_id": update.update_id})
        completed += 1
    return completed


async def run_forever(
    conn_factory: ConnFactory, client: httpx.AsyncClient, settings: Settings
) -> None:
    next_poll = 0.0
    while True:
        if time.monotonic() >= next_poll:
            next_poll = time.monotonic() + max(30, settings.owner_poll_seconds)
            try:
                await poll_owner(conn_factory, client, settings)
            except Exception as exc:
                # Never log command text, headers, URL or HTTP response (all may contain PII).
                logger.warning("owner inbox failed: %s", type(exc).__name__)
        if not settings.background_jobs:
            try:
                await deliver_due(
                    conn_factory,
                    client,
                    settings,
                    enrich=enrich_for_delivery,
                    event_types=COMMERCE_EVENTS,
                )
            except Exception as exc:
                logger.warning("commerce delivery failed: %s", type(exc).__name__)
        await asyncio.sleep(5)
