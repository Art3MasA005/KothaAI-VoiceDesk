"""Who is calling the admin API (PRD S11).

The token is a Supabase Auth access token from the panel's login. Rather than verifying the JWT
here, the backend asks Supabase Auth itself (GET /auth/v1/user): that works for both legacy and
asymmetric signing keys, needs no extra secret, and a signed-out session stops working at once.
Admin actions are rare, so the extra round trip is cheap. Anything unexpected means "not staff".
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

import httpx
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.models.admin import StaffUser

logger = logging.getLogger("kothabot.staff_auth")

AUTH_TIMEOUT_SECONDS = 5.0

TokenVerifier = Callable[[str | None], Awaitable[StaffUser | None]]


def supabase_verifier(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> TokenVerifier:
    async def verify(token: str | None) -> StaffUser | None:
        if not token or not settings.supabase_url or not settings.supabase_anon_key:
            return None  # fail closed
        try:
            async with httpx.AsyncClient(
                timeout=AUTH_TIMEOUT_SECONDS, transport=transport
            ) as client:
                response = await client.get(
                    f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
                    headers={
                        "apikey": settings.supabase_anon_key,
                        "Authorization": f"Bearer {token}",
                    },
                )
        except httpx.HTTPError as exc:
            logger.warning("supabase auth unreachable: %s", type(exc).__name__)
            return None
        if response.status_code != 200:
            return None
        user = response.json()
        try:
            return StaffUser(id=user.get("id"), role=(user.get("app_metadata") or {}).get("role"))
        except ValidationError:
            return None  # signed in, but not staff (no role or an unknown one)

    return verify
