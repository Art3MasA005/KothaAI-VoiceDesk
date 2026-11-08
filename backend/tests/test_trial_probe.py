"""Offline checks for the isolated, one-attempt, no-order trial capability probe."""

import time
from urllib.parse import parse_qs, urlencode
from xml.etree.ElementTree import fromstring

import httpx
import pytest

from backend.app.config import Settings
from backend.app.services.telephony_setup import SetupError
from backend.app.trial_probe import (
    AUDIO_NAMES,
    TTL_SECONDS,
    ProbeStore,
    create_probe_app,
    endpoint,
    place_one_trial_call,
    twilio_signature,
)

SID = "AC" + "a" * 32
CALL = "CA" + "b" * 32
TO = "+8801700000000"
FROM = "+12025550123"
ORIGIN = "https://probe.example.test"


def configured(**overrides):
    return Settings(
        _env_file=None,
        **{
            "twilio_account_sid": SID,
            "twilio_auth_token": "fake-private-token",
            "twilio_api_base_url": "https://api.twilio.com/2010-04-01",
            "twilio_trial_to_number": TO,
            "twilio_trial_from_number": FROM,
            **overrides,
        },
    )


@pytest.fixture
def prepared(tmp_path):
    store = ProbeStore(tmp_path)
    store.initialize()
    store.set_url(ORIGIN)
    (tmp_path / "audio").mkdir()
    for name in AUDIO_NAMES:
        (tmp_path / "audio" / f"{name}.mp3").write_bytes(b"fake-audio" * 200)
    return configured(), store


async def callback(client, settings, store, suffix, **changes):
    params = {"AccountSid": SID, "CallSid": CALL, "To": TO, "From": FROM, **changes}
    url = endpoint(store.read(), suffix)
    signature = twilio_signature(settings.twilio_auth_token, url, params)
    return await client.post(url, data=params, headers={"X-Twilio-Signature": signature})


def test_official_twilio_signature_vector():
    # https://github.com/twilio/twilio-python/blob/main/tests/unit/test_request_validator.py
    params = {
        "CallSid": "CA1234567890ABCDE",
        "Digits": "1234",
        "From": "+14158675309",
        "To": "+18005551212",
        "Caller": "+14158675309",
    }
    assert twilio_signature("12345", "https://mycompany.com/myapp.php?foo=1&bar=2", params) == (
        "RSOYDt4T1cUTdK1PDd93/VVr8B8="
    )


async def test_signed_demo_plays_bangla_gathers_one_digit_and_freezes_result(prepared):
    settings, store = prepared
    store.claim()
    app = create_probe_app(settings, store)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=ORIGIN) as client:
        voice = await callback(client, settings, store, "voice", ExtraFutureParam="supported")
        assert voice.status_code == 200
        root = fromstring(voice.text)
        assert root.find("Gather").attrib["numDigits"] == "1"
        assert root.find("Gather").attrib["input"] == "dtmf"
        assert root.find("Gather/Play").text.endswith("/audio/greeting.mp3")
        confirmed = await callback(client, settings, store, "digits", Digits="1")
        assert confirmed.status_code == 200 and "/confirmed.mp3" in confirmed.text
        replay = await callback(client, settings, store, "digits", Digits="2")
        assert replay.status_code == 200 and "/confirmed.mp3" in replay.text
        status = await callback(client, settings, store, "status", CallStatus="completed")
        assert status.status_code == 204
        await callback(client, settings, store, "status", CallStatus="ringing")
        assert store.public()["call_status"] == "completed"
        assert store.public()["result"] == "confirmed"
        health = (await client.get("/health")).json()
        assert health["order_writes"] is False
        assert not {"call_sid", "nonce", "public_url"} & store.public().keys()
        for path in ("/docs", "/openapi.json", "/admin", "/shop"):
            assert (await client.get(path)).status_code == 404


@pytest.mark.parametrize(
    "field,value",
    [("AccountSid", "AC" + "c" * 32), ("To", "+8801900000000"), ("From", "+12025550999")],
)
async def test_valid_signature_cannot_cross_account_or_phone_scope(prepared, field, value):
    settings, store = prepared
    store.claim()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_probe_app(settings, store))
    ) as c:
        response = await callback(c, settings, store, "voice", **{field: value})
        assert response.status_code == 403
    assert store.public()["voice_hits"] == 0


async def test_unsigned_tampered_duplicate_and_oversize_requests_rejected(prepared):
    settings, store = prepared
    store.claim()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_probe_app(settings, store))
    ) as c:
        url = endpoint(store.read(), "voice")
        assert (await c.post(url, data={})).status_code == 403
        params = {"AccountSid": SID, "CallSid": CALL, "To": TO, "From": FROM}
        signature = twilio_signature(settings.twilio_auth_token, url, params)
        headers = {
            "X-Twilio-Signature": signature,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        assert (
            await c.post(url, data={**params, "Digits": "1"}, headers=headers)
        ).status_code == 403
        assert (
            await c.post(url, content=urlencode(params) + "&To=other", headers=headers)
        ).status_code == 400
        assert (await c.post(url, content=b"a" * 8193, headers=headers)).status_code == 400
        wrong_url_signature = twilio_signature(
            settings.twilio_auth_token, url.replace("https:", "http:"), params
        )
        assert (
            await c.post(url, data=params, headers={"X-Twilio-Signature": wrong_url_signature})
        ).status_code == 403


@pytest.mark.parametrize("digit,result", [("1", "confirmed"), ("2", "declined"), ("", "noinput")])
async def test_digits_requires_voice_and_rejects_other_call(prepared, digit, result):
    settings, store = prepared
    store.claim()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_probe_app(settings, store))
    ) as c:
        assert (await callback(c, settings, store, "digits", Digits=digit)).status_code == 409
        assert (await callback(c, settings, store, "voice", CallSid="bad")).status_code == 409
        assert (await callback(c, settings, store, "voice")).status_code == 200
        assert (await callback(c, settings, store, "digits", Digits="12")).status_code == 400
        assert (
            await callback(c, settings, store, "digits", Digits=digit, CallSid="CA" + "c" * 32)
        ).status_code == 409
        assert (await callback(c, settings, store, "digits", Digits=digit)).status_code == 200
        assert store.public()["result"] == result
        assert (await callback(c, settings, store, "status", CallStatus="bogus")).status_code == 400


async def test_nonce_expiry_audio_and_pre_dial_gate(prepared):
    settings, store = prepared
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_probe_app(settings, store))
    ) as c:
        assert (await callback(c, settings, store, "voice")).status_code == 409
        assert (await c.get(endpoint(store.read(), "audio/greeting.mp3"))).status_code == 200
        assert (await c.get(endpoint(store.read(), "audio/secret.mp3"))).status_code == 404
        assert (await c.post(ORIGIN + "/probe/wrong/voice")).status_code == 404
        with store.connect() as db:
            db.execute("update probe set created=?", (time.time() - TTL_SECONDS - 1,))
        assert (await callback(c, settings, store, "voice")).status_code == 404
    with pytest.raises(SetupError, match="PROBE_EXPIRED"):
        store.claim()


def test_claim_survives_restart_and_rejects_url_changes(prepared):
    _, store = prepared
    store.claim()
    restarted = ProbeStore(store.folder)
    restarted.initialize()
    with pytest.raises(SetupError, match="PROBE_ALREADY_ATTEMPTED"):
        restarted.claim()
    with pytest.raises(SetupError, match="PROBE_ALREADY_ATTEMPTED"):
        restarted.set_url(ORIGIN)


@pytest.mark.parametrize(
    "url",
    [
        "http://unsafe.test",
        "https://user:pass@example.test",
        "https://example.test/path",
        "https://example.test?secret=1",
    ],
)
def test_public_url_must_be_https_origin(prepared, url):
    with pytest.raises(SetupError, match="INVALID_PUBLIC_URL"):
        prepared[1].set_url(url)


def provider(*, account_type="Trial", status="active", outcome="accepted"):
    posts = []

    def receive(request):
        if request.method == "GET":
            assert request.url.path.endswith(f"Accounts/{SID}.json")
            return httpx.Response(200, json={"sid": SID, "type": account_type, "status": status})
        assert request.method == "POST" and request.url.path.endswith("/Calls.json")
        posts.append(parse_qs(request.content.decode()))
        if outcome == "timeout":
            raise httpx.ReadTimeout("Must never leak authenticated URL or private token")
        if outcome == "rejected":
            return httpx.Response(
                400, json={"code": 21219, "message": f"Unverified {TO} {SID} fake-private-token"}
            )
        return httpx.Response(201, json={"sid": CALL, "status": "queued"})

    return httpx.MockTransport(receive), posts


async def test_exactly_one_trial_post_and_hard_duration_limit(prepared):
    settings, store = prepared
    transport, posts = provider()
    async with httpx.AsyncClient(transport=transport) as c:
        result = await place_one_trial_call(c, settings, store)
        assert result["http_status"] == 201 and result["call_status"] == "queued"
        with pytest.raises(SetupError, match="PROBE_ALREADY_ATTEMPTED"):
            await place_one_trial_call(c, settings, store)
    assert len(posts) == 1
    assert posts[0]["To"] == [TO] and posts[0]["From"] == [FROM]
    assert posts[0]["TimeLimit"] == ["60"] and posts[0]["Timeout"] == ["20"]
    assert posts[0]["Url"] == [endpoint(store.read(), "voice")]


@pytest.mark.parametrize(
    "account_type,status,code",
    [("Full", "active", "TRIAL_ONLY_NO_PAID_CALLS"), ("Trial", "suspended", "ACCOUNT_NOT_ACTIVE")],
)
async def test_never_calls_paid_or_inactive_account(prepared, account_type, status, code):
    settings, store = prepared
    transport, posts = provider(account_type=account_type, status=status)
    async with httpx.AsyncClient(transport=transport) as c:
        with pytest.raises(SetupError, match=code):
            await place_one_trial_call(c, settings, store)
    assert posts == [] and store.public()["attempted"] == 0


@pytest.mark.parametrize("number", ["+88001700000000", "01700000000", "+12025550123", ""])
async def test_malformed_or_non_bd_mobile_rejected_before_provider(prepared, number):
    _, store = prepared
    transport, posts = provider()
    async with httpx.AsyncClient(transport=transport) as c:
        with pytest.raises(SetupError, match="INVALID_TRIAL_CALL_CONFIGURATION"):
            await place_one_trial_call(c, configured(twilio_trial_to_number=number), store)
    assert posts == []


async def test_missing_audio_cannot_dial(prepared):
    settings, store = prepared
    (store.folder / "audio/greeting.mp3").unlink()
    transport, posts = provider()
    async with httpx.AsyncClient(transport=transport) as c:
        with pytest.raises(SetupError, match="AUDIO_NOT_PREPARED"):
            await place_one_trial_call(c, settings, store)
    assert posts == []


@pytest.mark.parametrize("outcome", ["timeout", "rejected"])
async def test_ambiguous_or_rejected_call_never_retried_and_errors_redacted(prepared, outcome):
    settings, store = prepared
    transport, posts = provider(outcome=outcome)
    async with httpx.AsyncClient(transport=transport) as c:
        if outcome == "timeout":
            with pytest.raises(SetupError, match="CALL_SUBMISSION_UNKNOWN_NO_RETRY"):
                await place_one_trial_call(c, settings, store)
        else:
            assert (await place_one_trial_call(c, settings, store))["error_code"] == 21219
        with pytest.raises(SetupError, match="PROBE_ALREADY_ATTEMPTED"):
            await place_one_trial_call(c, settings, store)
    assert len(posts) == 1
    public = str(store.public())
    assert TO not in public and SID not in public and "fake-private-token" not in public
