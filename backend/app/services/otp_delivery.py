"""How a one-time code reaches the customer. The backend makes and checks codes; delivery is
only transport (PRD S3: "n8n only delivers the email").

`OTP_DELIVERY=n8n` posts one signed event to n8n, which sends the email. It goes straight out,
not through the outbox (CLAUDE.md rule 17 is relaxed for this one event): the customer is
waiting for the code, and a code must not sit in a database table. If n8n does not answer in a
few seconds the request fails, and the agent says the code could not be sent.

`OTP_DELIVERY=dev_console` prints the code on the backend's own terminal for local testing. It
is written straight to stderr, never through logging, so it cannot reach log files, Langfuse or
Sentry.
"""

from __future__ import annotations

import sys
import uuid
from typing import Protocol

import httpx

from backend.app.config import Settings
from backend.app.services.events import EventDeliveryError, configured, post_signed

OTP_SEND_TIMEOUT = 5.0


class OtpDeliveryError(Exception):
    """The code could not be sent; the challenge must not be usable."""


class OtpSender(Protocol):
    async def send(self, *, email: str, order_id: str, code: str) -> None: ...


class DevConsoleSender:
    async def send(self, *, email: str, order_id: str, code: str) -> None:
        print(
            f"\n[DEV OTP - local testing only] order {order_id}: code {code}\n",
            file=sys.stderr,
            flush=True,
        )


class N8nSender:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.client = client

    async def send(self, *, email: str, order_id: str, code: str) -> None:
        data = {"to_email": email, "order_id": order_id, "code": code, "valid_minutes": 5}
        try:
            if self.client is not None:
                await self._post(self.client, data)
            else:
                async with httpx.AsyncClient() as client:
                    await self._post(client, data)
        except EventDeliveryError as exc:  # its message never contains the code or the address
            raise OtpDeliveryError(str(exc)) from exc

    async def _post(self, client: httpx.AsyncClient, data: dict[str, object]) -> None:
        await post_signed(
            client, self.settings, "otp.requested", str(uuid.uuid4()), data, OTP_SEND_TIMEOUT
        )


class NotConfiguredSender:
    async def send(self, *, email: str, order_id: str, code: str) -> None:
        raise OtpDeliveryError("OTP delivery is not configured")


def sender_for(settings: Settings) -> OtpSender:
    if settings.otp_delivery == "dev_console":
        return DevConsoleSender()
    if settings.otp_delivery == "n8n" and configured(settings):
        return N8nSender(settings)
    return NotConfiguredSender()
