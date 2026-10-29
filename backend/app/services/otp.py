"""Step-up verification with a one-time code (PRD S3), required before an address change.

Codes are 6 digits, valid for 5 minutes, with 3 tries. Only an HMAC of the code is stored, keyed
with OTP_SECRET, so a database leak does not allow guessing the million possible codes offline.
A session may ask for at most 3 codes, 30 seconds apart, so the email cannot be spammed.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg

from backend.app.adapters.base import ShopAdapter
from backend.app.config import Settings, get_settings
from backend.app.models.agent import OtpRequested, OtpVerifyRequest, OtpVerifyResult
from backend.app.models.errors import ToolError
from backend.app.services.orders import require_verified
from backend.app.services.otp_delivery import OtpDeliveryError, OtpSender, sender_for
from backend.app.services.redaction import mask_email
from backend.app.services.sessions import Session

OTP_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 3
MAX_REQUESTS_PER_SESSION = 3
RESEND_COOLDOWN = timedelta(seconds=30)


# Indirection so tests can supply settings and a recording sender without touching .env.
def _settings() -> Settings:
    return get_settings()


def _sender(settings: Settings) -> OtpSender:
    return sender_for(settings)


def code_hash(secret: str, challenge_id: uuid.UUID, code: str) -> str:
    # Bound to the challenge id, so a code can never be replayed against another challenge.
    return hmac.new(secret.encode(), f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


async def request_otp(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, _req: object
) -> OtpRequested:
    order_id = require_verified(session)
    settings = _settings()
    if not settings.otp_secret:
        raise ToolError("OTP_UNAVAILABLE")  # fail closed: never issue unkeyed codes

    previous = await conn.fetch(
        "select created_at from otp_challenges where session_id = $1 order by created_at desc",
        session.id,
    )
    if len(previous) >= MAX_REQUESTS_PER_SESSION:
        raise ToolError("OTP_REQUEST_LIMIT")
    if previous and datetime.now(UTC) - previous[0]["created_at"] < RESEND_COOLDOWN:
        raise ToolError("RATE_LIMITED")

    email = await shop.customer_email(order_id)
    if not email:
        raise ToolError("OTP_UNAVAILABLE")

    # Only the newest code works.
    await conn.execute(
        "update otp_challenges set expires_at = now() "
        "where session_id = $1 and verified_at is null and expires_at > now()",
        session.id,
    )
    challenge_id = uuid.uuid4()
    code = f"{secrets.randbelow(10**6):06d}"
    await conn.execute(
        "insert into otp_challenges (id, session_id, order_id, code_hash, expires_at) "
        "values ($1, $2, $3, $4, now() + $5::interval)",
        challenge_id,
        session.id,
        order_id,
        code_hash(settings.otp_secret, challenge_id, code),
        OTP_TTL,
    )
    try:
        await _sender(settings).send(email=email, order_id=order_id, code=code)
    except OtpDeliveryError as exc:
        # Raising rolls back the insert: an undelivered code never exists.
        raise ToolError("OTP_UNAVAILABLE") from exc
    return OtpRequested(
        sent=True, masked_email=mask_email(email), expires_in_seconds=int(OTP_TTL.total_seconds())
    )


async def verify_otp(
    conn: asyncpg.Connection, shop: ShopAdapter, session: Session, req: OtpVerifyRequest
) -> OtpVerifyResult:
    require_verified(session)
    settings = _settings()
    if not settings.otp_secret:
        raise ToolError("OTP_UNAVAILABLE")
    row = await conn.fetchrow(
        "select id, code_hash, expires_at, attempts, verified_at from otp_challenges "
        "where session_id = $1 order by created_at desc limit 1 for update",
        session.id,
    )
    if row is None:
        raise ToolError("OTP_NOT_REQUESTED")
    if row["verified_at"] is not None:
        return OtpVerifyResult(verified=True, attempts_left=MAX_ATTEMPTS - row["attempts"])
    if row["attempts"] >= MAX_ATTEMPTS:
        raise ToolError("OTP_ATTEMPTS_EXCEEDED")
    if row["expires_at"] <= datetime.now(UTC):
        raise ToolError("OTP_EXPIRED")

    expected = row["code_hash"]
    actual = code_hash(settings.otp_secret, row["id"], req.code)
    if not hmac.compare_digest(expected, actual):
        attempts = row["attempts"] + 1
        await conn.execute(
            "update otp_challenges set attempts = $2 where id = $1", row["id"], attempts
        )
        return OtpVerifyResult(verified=False, attempts_left=MAX_ATTEMPTS - attempts)

    await conn.execute("update otp_challenges set verified_at = now() where id = $1", row["id"])
    await conn.execute(
        "update call_sessions set verification_level = 'otp' where id = $1", session.id
    )
    return OtpVerifyResult(verified=True, attempts_left=MAX_ATTEMPTS - row["attempts"])
