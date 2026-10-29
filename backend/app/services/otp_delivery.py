"""How a one-time code reaches the customer. The backend makes and checks codes; delivery is
only transport (PRD S3: "n8n only delivers the email").

n8n email delivery arrives in M4. Until then `OTP_DELIVERY=dev_console` prints the code on the
backend's own terminal for local testing. It is written straight to stderr, never through
logging, so it cannot reach log files, Langfuse or Sentry.
"""

from __future__ import annotations

import sys
from typing import Protocol

from backend.app.config import Settings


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


class NotConfiguredSender:
    async def send(self, *, email: str, order_id: str, code: str) -> None:
        raise OtpDeliveryError("OTP delivery is not configured (n8n email arrives in M4)")


def sender_for(settings: Settings) -> OtpSender:
    if settings.otp_delivery == "dev_console":
        return DevConsoleSender()
    return NotConfiguredSender()
