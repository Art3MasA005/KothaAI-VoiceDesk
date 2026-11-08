"""No-charge setup checks: only GET Twilio requests and explicit LiveKit provisioning."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from livekit import api

from backend.app.config import Settings
from backend.app.services.telephony_setup import (
    SetupCheck,
    SetupError,
    inspect_twilio,
    link_livekit,
)

SID = "AC" + "a" * 32
TK = "TK" + "b" * 32
CL = "CL" + "c" * 32
FROM = "+12025550123"
DOMAIN = "deshi-test.pstn.twilio.com"


def configured(**overrides):
    return Settings(
        _env_file=None,
        **{
            "calling_provider": "twilio",
            "twilio_account_sid": SID,
            "twilio_auth_token": "private-auth-token",
            "twilio_trunk_sid": TK,
            "twilio_api_base_url": "https://api.twilio.com/2010-04-01",
            "twilio_trunking_base_url": "https://trunking.twilio.com/v1",
            "twilio_from_number": FROM,
            "twilio_sip_username": "deshi-test",
            "twilio_sip_password": "private-sip-password",
            "livekit_url": "wss://test.livekit.cloud",
            "livekit_api_key": "test-key",
            "livekit_api_secret": "private-livekit-secret",
            **overrides,
        },
    )


def receiver(
    *,
    account_type="Full",
    status="active",
    owned=True,
    verified=False,
    username=True,
    domain=DOMAIN,
):
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "GET"  # no number purchase, call, or Twilio mutation
        path = request.url.path
        if path.endswith(f"Accounts/{SID}.json"):
            return httpx.Response(200, json={"sid": SID, "status": status, "type": account_type})
        if path.endswith(f"Trunks/{TK}"):
            return httpx.Response(200, json={"sid": TK, "account_sid": SID, "domain_name": domain})
        if path.endswith("IncomingPhoneNumbers.json"):
            return httpx.Response(
                200,
                json={
                    "incoming_phone_numbers": [
                        {"phone_number": FROM, "capabilities": {"voice": True}}
                    ]
                    if owned
                    else []
                },
            )
        if path.endswith("OutgoingCallerIds.json"):
            return httpx.Response(
                200, json={"outgoing_caller_ids": [{"phone_number": FROM}] if verified else []}
            )
        if path.endswith("CredentialLists"):
            return httpx.Response(200, json={"credential_lists": [{"sid": CL}]})
        if path.endswith("Credentials.json"):
            return httpx.Response(
                200,
                json={"credentials": [{"username": "deshi-test" if username else "other-user"}]},
            )
        pytest.fail("unexpected provider endpoint")

    return httpx.MockTransport(handle), requests


async def test_trial_stops_before_trunk_and_never_claims_ai_calling_is_enabled():
    transport, requests = receiver(account_type="Trial")
    async with httpx.AsyncClient(transport=transport) as client:
        result = await inspect_twilio(client, configured())
    assert result.status == "TRIAL_REQUIRES_UPGRADE"
    assert result.account_type == "Trial" and len(requests) == 1
    assert result.public()["customer_calls_enabled"] is False


@pytest.mark.parametrize("owned,verified", [(True, False), (False, True)])
async def test_full_account_checks_owned_or_verified_from_number(owned, verified):
    transport, requests = receiver(owned=owned, verified=verified)
    async with httpx.AsyncClient(transport=transport) as client:
        result = await inspect_twilio(client, configured())
    assert result.status == "TWILIO_SETUP_CHECKED" and result.domain == DOMAIN
    output = json.dumps(result.public())
    for secret in ("private-auth-token", "private-sip-password", FROM, DOMAIN, "deshi-test"):
        assert secret not in output
    assert len(requests) == (5 if owned else 6)


@pytest.mark.parametrize(
    "kwargs,code",
    [
        ({"status": "suspended"}, "TWILIO_ACCOUNT_NOT_ACTIVE"),
        ({"owned": False, "verified": False}, "FROM_NUMBER_NOT_AUTHORIZED"),
        ({"username": False}, "SIP_USERNAME_NOT_ATTACHED_TO_TRUNK"),
        ({"domain": "attacker.invalid"}, "INVALID_TWILIO_TRUNK"),
        ({"account_type": "unknown"}, "UNKNOWN_TWILIO_ACCOUNT_TYPE"),
    ],
)
async def test_wrong_account_number_credentials_and_domain_are_refused(kwargs, code):
    transport, _ = receiver(**kwargs)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(SetupError, match=f"^{code}$"):
            await inspect_twilio(client, configured())


async def test_missing_credentials_never_make_a_request():
    transport, requests = receiver()
    async with httpx.AsyncClient(transport=transport) as client:
        result = await inspect_twilio(client, configured(twilio_auth_token=""))
    assert result.missing == ["TWILIO_AUTH_TOKEN"] and requests == []


@pytest.mark.parametrize(
    "url",
    ["http://api.twilio.com/2010-04-01", "https://api.twilio.com.attacker.invalid/2010-04-01"],
)
async def test_api_credentials_cannot_be_redirected_to_another_host(url):
    transport, requests = receiver()
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(SetupError, match="INVALID_TWILIO_API_URL"):
            await inspect_twilio(client, configured(twilio_api_base_url=url))
    assert requests == []


async def test_provider_auth_error_does_not_echo_private_response():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(401, json={"message": "private-auth-token"})
        )
    ) as client:
        with pytest.raises(SetupError) as exc:
            await inspect_twilio(client, configured())
    assert str(exc.value) == "TWILIO_ACCESS_DENIED"
    assert "private-sip-password" not in repr(configured())
    assert "private-auth-token" not in repr(configured())


def fake_sip(items):
    return SimpleNamespace(
        list_sip_outbound_trunk=AsyncMock(return_value=SimpleNamespace(items=items)),
        create_sip_outbound_trunk=AsyncMock(
            return_value=api.SIPOutboundTrunkInfo(
                sip_trunk_id="ST_test", address=DOMAIN, numbers=[FROM], auth_username="deshi-test"
            )
        ),
    )


async def test_read_only_check_never_creates_a_livekit_trunk():
    sip = fake_sip([])
    check = SetupCheck("TWILIO_SETUP_CHECKED", domain=DOMAIN)
    result = await link_livekit(sip, configured(), check)
    assert result.status == "LIVEKIT_NOT_LINKED"
    sip.create_sip_outbound_trunk.assert_not_awaited()


async def test_explicit_link_creates_once_then_reuses_matching_trunk():
    sip = fake_sip([])
    check = SetupCheck("TWILIO_SETUP_CHECKED", domain=DOMAIN)
    result = await link_livekit(sip, configured(), check, create=True)
    assert result.livekit_linked and result.livekit_trunk_id == "ST_test"
    created = sip.create_sip_outbound_trunk.await_args.args[0].trunk
    assert created.auth_password == "private-sip-password" and created.address == DOMAIN
    sip.list_sip_outbound_trunk.return_value = SimpleNamespace(
        items=[sip.create_sip_outbound_trunk.return_value]
    )
    again = await link_livekit(sip, configured(), check, create=True)
    assert again.livekit_trunk_id == result.livekit_trunk_id
    assert sip.create_sip_outbound_trunk.await_count == 1


async def test_configured_livekit_id_cannot_silently_overwrite_another_trunk():
    sip = fake_sip(
        [
            api.SIPOutboundTrunkInfo(
                sip_trunk_id="ST_other", address="other.pstn.twilio.com", numbers=[FROM]
            )
        ]
    )
    with pytest.raises(SetupError, match="LIVEKIT_TRUNK_MISMATCH"):
        await link_livekit(
            sip,
            configured(livekit_outbound_trunk_id="ST_other"),
            SetupCheck("TWILIO_SETUP_CHECKED", domain=DOMAIN),
            create=True,
        )
    sip.create_sip_outbound_trunk.assert_not_awaited()


async def test_link_requires_a_completed_twilio_check():
    sip = fake_sip([])
    with pytest.raises(SetupError, match="TWILIO_CHECK_REQUIRED"):
        await link_livekit(sip, configured(), SetupCheck("TRIAL_REQUIRES_UPGRADE"), create=True)
    sip.list_sip_outbound_trunk.assert_not_awaited()
