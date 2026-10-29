"""request_otp / verify_otp (PRD S3): success, bad input, wrong state, unauthorized, abuse."""

from agent_helpers import audit_rows, open_session, verified_session

ORDER = "DB-10240"  # Nusrat's packed order: the address can still change


async def request(client, headers):
    return await client.post("/agent/v1/otp/request", json={}, headers=headers)


async def verify(client, headers, code):
    return await client.post("/agent/v1/otp/verify", json={"code": code}, headers=headers)


def wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


# --- the happy path -------------------------------------------------------------------------


async def test_full_address_change_with_an_emailed_code(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    r = await request(client, headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sent"] is True and body["expires_in_seconds"] == 300
    assert body["masked_email"].startswith(("c", "m")) and "•" in body["masked_email"]
    (sent,) = otp_outbox.sent
    assert sent["order_id"] == ORDER and len(sent["code"]) == 6
    assert sent["code"] not in r.text  # the code never travels back to the agent

    r = await verify(client, headers, sent["code"])
    assert r.json() == {"verified": True, "attempts_left": 3}
    assert await aconn.fetchval("select verification_level::text from call_sessions") == "otp"

    new_address = "বাড়ি ৫, উপশহর, রাজশাহী"
    action = (
        await client.post(
            "/agent/v1/actions/prepare",
            json={"type": "change_address", "params": {"address": new_address}},
            headers=headers,
        )
    ).json()
    r = await client.post(
        "/agent/v1/actions/commit", json={"action_id": action["action_id"]}, headers=headers
    )
    assert r.status_code == 200
    assert await aconn.fetchval("select address from orders where id = $1", ORDER) == new_address


async def test_bangla_digits_are_accepted(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    code = otp_outbox.sent[0]["code"]
    bangla = code.translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
    assert (await verify(client, headers, bangla)).json()["verified"] is True


# --- storage and audit ----------------------------------------------------------------------


async def test_only_a_keyed_hash_of_the_code_is_stored(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    code = otp_outbox.sent[0]["code"]
    row = await aconn.fetchrow("select * from otp_challenges")
    assert code not in str(dict(row)) and len(row["code_hash"]) == 64


async def test_the_code_never_reaches_the_audit_log(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    code = otp_outbox.sent[0]["code"]
    await verify(client, headers, code)
    (row,) = await audit_rows(aconn, "verify_otp")
    assert row["args_redacted"] == {"code": "•" * 6}


# --- wrong codes, expiry, limits ------------------------------------------------------------


async def test_three_wrong_codes_burn_the_challenge(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    code = otp_outbox.sent[0]["code"]
    left = [(await verify(client, headers, wrong(code))).json()["attempts_left"] for _ in range(3)]
    assert left == [2, 1, 0]
    r = await verify(client, headers, code)  # even the right code is refused now
    assert r.status_code == 429 and r.json()["code"] == "OTP_ATTEMPTS_EXCEEDED"
    assert await aconn.fetchval("select verification_level::text from call_sessions") == "basic"


async def test_an_expired_code_is_refused(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    await aconn.execute("update otp_challenges set expires_at = now() - interval '1 second'")
    r = await verify(client, headers, otp_outbox.sent[0]["code"])
    assert r.status_code == 410 and r.json()["code"] == "OTP_EXPIRED"


async def test_a_new_code_replaces_the_old_one(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    await request(client, headers)
    await aconn.execute("update otp_challenges set created_at = now() - interval '1 minute'")
    await request(client, headers)
    old, new = otp_outbox.sent[0]["code"], otp_outbox.sent[1]["code"]
    if old != new:
        assert (await verify(client, headers, old)).json()["verified"] is False
    assert (await verify(client, headers, new)).json()["verified"] is True


async def test_resend_needs_a_pause_and_is_capped(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    assert (await request(client, headers)).status_code == 200
    r = await request(client, headers)  # immediately again
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    for _ in range(2):
        await aconn.execute(
            "update otp_challenges set created_at = created_at - interval '1 minute'"
        )
        assert (await request(client, headers)).status_code == 200
    await aconn.execute("update otp_challenges set created_at = created_at - interval '1 minute'")
    r = await request(client, headers)
    assert r.status_code == 429 and r.json()["code"] == "OTP_REQUEST_LIMIT"
    assert len(otp_outbox.sent) == 3


# --- refusals -------------------------------------------------------------------------------


async def test_otp_needs_a_verified_caller(client, otp_outbox):
    headers = await open_session(client)
    for r in (await request(client, headers), await verify(client, headers, "123456")):
        assert r.status_code == 403 and r.json()["code"] == "NOT_VERIFIED"
    assert otp_outbox.sent == []


async def test_otp_unauthorized(client):
    assert (await client.post("/agent/v1/otp/request", json={})).status_code == 401
    assert (await client.post("/agent/v1/otp/verify", json={"code": "123456"})).status_code == 401


async def test_verify_without_a_request(client, aconn):
    headers = await verified_session(client, aconn, ORDER)
    r = await verify(client, headers, "123456")
    assert r.status_code == 409 and r.json()["code"] == "OTP_NOT_REQUESTED"


async def test_bad_codes_are_invalid_input(client, aconn):
    headers = await verified_session(client, aconn, ORDER)
    for bad in ("12345", "1234567", "12a456", "", None):
        r = await client.post("/agent/v1/otp/verify", json={"code": bad}, headers=headers)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", bad
    r = await client.post(
        "/agent/v1/otp/request", json={"email": "attacker@evil.example"}, headers=headers
    )
    assert r.status_code == 422  # the email always comes from the order, never from the caller


async def test_a_code_from_another_session_does_not_work(client, aconn, otp_outbox):
    victim = await verified_session(client, aconn, ORDER)
    await request(client, victim)
    attacker = await verified_session(client, aconn, ORDER)
    r = await verify(client, attacker, otp_outbox.sent[0]["code"])
    assert r.status_code == 409 and r.json()["code"] == "OTP_NOT_REQUESTED"


async def test_failed_delivery_leaves_no_usable_code(client, aconn, otp_outbox):
    headers = await verified_session(client, aconn, ORDER)
    otp_outbox.fail = True
    r = await request(client, headers)
    assert r.status_code == 503 and r.json()["code"] == "OTP_UNAVAILABLE"
    assert await aconn.fetchval("select count(*) from otp_challenges") == 0


async def test_without_a_secret_otp_fails_closed(client, aconn, otp_outbox, monkeypatch):
    from backend.app.config import Settings
    from backend.app.services import otp

    monkeypatch.setattr(otp, "_settings", lambda: Settings(_env_file=None, otp_secret=""))
    headers = await verified_session(client, aconn, ORDER)
    r = await request(client, headers)
    assert r.status_code == 503 and r.json()["code"] == "OTP_UNAVAILABLE"
    assert otp_outbox.sent == []
