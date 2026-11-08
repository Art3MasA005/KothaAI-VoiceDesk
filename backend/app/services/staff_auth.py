"""Who is calling: admin-panel staff (PRD S11) or a shop customer (decisions.md).

The token is a Supabase Auth access token from the web app's login. Rather than verifying the
JWT here, the backend asks Supabase Auth itself (GET /auth/v1/user): that works for both legacy
and asymmetric signing keys, needs no extra secret, and a signed-out session stops working at
once. Anything unexpected means "nobody".
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.models.admin import StaffUser
from backend.app.models.shop import ShopUser

logger = logging.getLogger("kothabot.staff_auth")

AUTH_TIMEOUT_SECONDS = 5.0

TokenVerifier = Callable[[str | None], Awaitable[StaffUser | None]]
ShopVerifier = Callable[[str | None], Awaitable[ShopUser | None]]


async def _supabase_user(
    settings: Settings, transport: httpx.AsyncBaseTransport | None, token: str | None
) -> dict[str, Any] | None:
    if not token or not settings.supabase_url or not settings.supabase_anon_key:
        return None  # fail closed
    try:
        async with httpx.AsyncClient(timeout=AUTH_TIMEOUT_SECONDS, transport=transport) as client:
            response = await client.get(
                f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
                headers={"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        logger.warning("supabase auth unreachable: %s", type(exc).__name__)
        return None
    if response.status_code != 200:
        return None
    return response.json()


def supabase_verifier(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> TokenVerifier:
    async def verify(token: str | None) -> StaffUser | None:
        user = await _supabase_user(settings, transport, token)
        if user is None:
            return None
        try:
            return StaffUser(id=user.get("id"), role=(user.get("app_metadata") or {}).get("role"))
        except ValidationError:
            return None  # signed in, but not staff (no role or an unknown one)

    return verify


def shop_verifier(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> ShopVerifier:
    async def verify(token: str | None) -> ShopUser | None:
        user = await _supabase_user(settings, transport, token)
        # An account without a confirmed email could carry someone else's address.
        if user is None or not user.get("email") or not user.get("email_confirmed_at"):
            return None
        try:
            return ShopUser(id=user.get("id"), email=user["email"])
        except ValidationError:
            return None

    return verify
