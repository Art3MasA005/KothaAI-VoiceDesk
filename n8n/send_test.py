"""Checks the backend -> n8n connection: sends one signed test event and says what happened.

Run from the repo root:  .venv\\Scripts\\python.exe n8n/send_test.py [handoff|summary]
It uses N8N_WEBHOOK_URL and N8N_WEBHOOK_SECRET from .env and sends a real event, so the matching
workflow runs (handoff = a Telegram message; summary = an email only if to_email is set below).
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import get_settings  # noqa: E402
from backend.app.services.events import EventDeliveryError, configured, post_signed  # noqa: E402

EVENTS = {
    "handoff": (
        "handoff.created",
        {"ticket_id": 0, "channel": "test", "order_id": None, "reason": "connection test"},
    ),
    "summary": (
        "conversation.summary",
        {
            "to_email": "",
            "order_id": None,
            "summary": "Connection test.",
            "follow_up_needed": False,
        },
    ),
}

HINTS = {
    "HTTP 404": "n8n does not know this path: is the workflow Active? Is N8N_WEBHOOK_URL right?",
    "HTTP 500": "n8n refused or failed: check Executions. Usually the secret in 'Verify signature' "
    "differs from N8N_WEBHOOK_SECRET, or the Telegram/Email node has no credential.",
    "ConnectError": "n8n is not reachable at N8N_WEBHOOK_URL: is it running?",
}


async def main(kind: str) -> int:
    settings = get_settings()
    if not configured(settings):
        print("N8N_WEBHOOK_URL and N8N_WEBHOOK_SECRET must both be set in .env")
        return 1
    event_type, data = EVENTS[kind]
    try:
        async with httpx.AsyncClient() as client:
            await post_signed(client, settings, event_type, str(uuid.uuid4()), data)
    except EventDeliveryError as exc:
        print(f"FAILED: {exc}")
        print(HINTS.get(str(exc), "see n8n Executions for details"))
        return 1
    print(f"OK: n8n accepted the signed {event_type} event")
    return 0


if __name__ == "__main__":
    choice = sys.argv[1] if len(sys.argv) > 1 else "handoff"
    if choice not in EVENTS:
        sys.exit(f"usage: send_test.py [{'|'.join(EVENTS)}]")
    sys.exit(asyncio.run(main(choice)))
