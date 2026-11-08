"""Call-free Twilio setup checks. No number purchases, customer calls or order writes."""

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from livekit import api

from backend.app.config import Settings

ACCOUNT_FIELDS = ("twilio_account_sid", "twilio_auth_token", "twilio_api_base_url")
TRUNK_FIELDS = (
    "twilio_trunk_sid",
    "twilio_trunking_base_url",
    "twilio_from_number",
    "twilio_sip_username",
    "twilio_sip_password",
)
LIVEKIT_FIELDS = ("livekit_url", "livekit_api_key", "livekit_api_secret")


class SetupError(Exception):
    """Only static codes reach the CLI; provider responses and secrets never do."""


@dataclass
class SetupCheck:
    status: str
    missing: list[str] = field(default_factory=list)
    account_type: str | None = None
    # Server-returned domain is used internally for linking, not printed with credentials.
    domain: str = field(default="", repr=False)
    livekit_linked: bool = False
    livekit_trunk_id: str = ""

    def public(self) -> dict:
        return {
            "status": self.status,
            "missing": self.missing,
            "account_type": self.account_type,
            "livekit_linked": self.livekit_linked,
            "livekit_trunk_id": self.livekit_trunk_id,
            "customer_calls_enabled": False,
            "note": "Setup check only. SIP password, destination permission and live audio "
            "need a later test. Outbound customer-call worker is not implemented yet.",
        }


def missing_fields(settings: Settings, fields: tuple[str, ...]) -> list[str]:
    return [name.upper() for name in fields if not getattr(settings, name).strip()]


def local_check(settings: Settings) -> SetupCheck:
    if settings.calling_provider != "twilio":
        return SetupCheck("CALLING_PROVIDER_NOT_TWILIO")
    missing = missing_fields(settings, ACCOUNT_FIELDS)
    return SetupCheck("MISSING_CONFIGURATION" if missing else "ACCOUNT_NOT_CHECKED", missing)


def _base(value: str, host: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.netloc != host or parsed.query or parsed.fragment:
        raise SetupError("INVALID_TWILIO_API_URL")
    return value.rstrip("/")


async def _get(client: httpx.AsyncClient, settings: Settings, url: str, **kwargs) -> dict:
    try:
        response = await client.get(
            url,
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            timeout=10,
            follow_redirects=False,
            **kwargs,
        )
    except httpx.HTTPError:
        raise SetupError("TWILIO_UNREACHABLE") from None
    if response.status_code in (401, 403):
        raise SetupError("TWILIO_ACCESS_DENIED")
    if response.status_code != 200:
        raise SetupError(f"TWILIO_HTTP_{response.status_code}")
    try:
        value = response.json()
    except ValueError:
        raise SetupError("INVALID_TWILIO_RESPONSE") from None
    if not isinstance(value, dict):
        raise SetupError("INVALID_TWILIO_RESPONSE")
    return value


async def inspect_twilio(client: httpx.AsyncClient, settings: Settings) -> SetupCheck:
    local = local_check(settings)
    if local.status != "ACCOUNT_NOT_CHECKED":
        return local
    sid = settings.twilio_account_sid
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid):
        raise SetupError("INVALID_TWILIO_ACCOUNT_SID")
    base = _base(settings.twilio_api_base_url, "api.twilio.com")
    account = await _get(client, settings, f"{base}/Accounts/{sid}.json")
    if account.get("sid") != sid or account.get("status") != "active":
        raise SetupError("TWILIO_ACCOUNT_NOT_ACTIVE")
    if account.get("type") == "Trial":
        return SetupCheck("TRIAL_REQUIRES_UPGRADE", account_type="Trial")
    if account.get("type") != "Full":
        raise SetupError("UNKNOWN_TWILIO_ACCOUNT_TYPE")
    missing = missing_fields(settings, TRUNK_FIELDS)
    if missing:
        return SetupCheck("MISSING_CONFIGURATION", missing, account_type="Full")
    tk = settings.twilio_trunk_sid
    if not re.fullmatch(r"TK[0-9a-fA-F]{32}", tk):
        raise SetupError("INVALID_TWILIO_TRUNK_SID")
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", settings.twilio_from_number):
        raise SetupError("INVALID_FROM_NUMBER")
    trunk_base = _base(settings.twilio_trunking_base_url, "trunking.twilio.com")
    trunk = await _get(client, settings, f"{trunk_base}/Trunks/{tk}")
    domain = trunk.get("domain_name", "")
    if (
        trunk.get("account_sid") != sid
        or trunk.get("sid") != tk
        or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.pstn\.twilio\.com", domain)
    ):
        raise SetupError("INVALID_TWILIO_TRUNK")
    # An authorized existing caller ID can be used; never assume the shop's public support
    # number or a number typed into .env is provider-authorized.
    query = {"PhoneNumber": settings.twilio_from_number, "PageSize": 1000}
    numbers = await _get(
        client, settings, f"{base}/Accounts/{sid}/IncomingPhoneNumbers.json", params=query
    )
    authorized = any(
        n.get("phone_number") == settings.twilio_from_number
        and n.get("capabilities", {}).get("voice")
        for n in numbers.get("incoming_phone_numbers", [])
    )
    if not authorized:
        verified = await _get(
            client, settings, f"{base}/Accounts/{sid}/OutgoingCallerIds.json", params=query
        )
        authorized = any(
            n.get("phone_number") == settings.twilio_from_number
            for n in verified.get("outgoing_caller_ids", [])
        )
    if not authorized:
        raise SetupError("FROM_NUMBER_NOT_AUTHORIZED")
    lists = await _get(
        client, settings, f"{trunk_base}/Trunks/{tk}/CredentialLists", params={"PageSize": 1000}
    )
    username_found = False
    for item in lists.get("credential_lists", []):
        cl = item.get("sid", "")
        if not re.fullmatch(r"CL[0-9a-fA-F]{32}", cl):
            raise SetupError("INVALID_TWILIO_CREDENTIAL_LIST")
        credentials = await _get(
            client,
            settings,
            f"{base}/Accounts/{sid}/SIP/CredentialLists/{cl}/Credentials.json",
            params={"PageSize": 1000},
        )
        username_found = any(
            c.get("username") == settings.twilio_sip_username
            for c in credentials.get("credentials", [])
        )
        if username_found:
            break
    if not username_found:
        raise SetupError("SIP_USERNAME_NOT_ATTACHED_TO_TRUNK")
    return SetupCheck("TWILIO_SETUP_CHECKED", account_type="Full", domain=domain)


def _matching(trunk, settings: Settings, domain: str) -> bool:
    return (
        trunk.address == domain
        and list(trunk.numbers) == [settings.twilio_from_number]
        and trunk.auth_username == settings.twilio_sip_username
    )


async def link_livekit(
    sip, settings: Settings, check: SetupCheck, *, create: bool = False
) -> SetupCheck:
    if check.status != "TWILIO_SETUP_CHECKED" or not check.domain:
        raise SetupError("TWILIO_CHECK_REQUIRED")
    missing = missing_fields(settings, LIVEKIT_FIELDS)
    if missing:
        return SetupCheck("MISSING_CONFIGURATION", missing, account_type=check.account_type)
    found = await sip.list_sip_outbound_trunk(api.ListSIPOutboundTrunkRequest())
    if settings.livekit_outbound_trunk_id:
        candidates = [
            t for t in found.items if t.sip_trunk_id == settings.livekit_outbound_trunk_id
        ]
        if len(candidates) != 1 or not _matching(candidates[0], settings, check.domain):
            raise SetupError("LIVEKIT_TRUNK_MISMATCH")
    else:
        candidates = [t for t in found.items if _matching(t, settings, check.domain)]
        if len(candidates) > 1:
            raise SetupError("MULTIPLE_MATCHING_LIVEKIT_TRUNKS")
    if candidates:
        trunk = candidates[0]
    elif create:
        trunk = await sip.create_sip_outbound_trunk(
            api.CreateSIPOutboundTrunkRequest(
                trunk=api.SIPOutboundTrunkInfo(
                    name="Deshi Bazar - Twilio outbound",
                    address=check.domain,
                    numbers=[settings.twilio_from_number],
                    auth_username=settings.twilio_sip_username,
                    auth_password=settings.twilio_sip_password,
                )
            )
        )
    else:
        return SetupCheck("LIVEKIT_NOT_LINKED", account_type="Full")
    if not trunk.sip_trunk_id:
        raise SetupError("INVALID_LIVEKIT_TRUNK_RESPONSE")
    return SetupCheck(
        "SETUP_LINKED",
        account_type="Full",
        livekit_linked=True,
        livekit_trunk_id=trunk.sip_trunk_id,
    )
