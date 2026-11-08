"""Sessions, verify_caller and get_order_status: success, bad input, wrong state, unauthorized."""

from agent_helpers import (
    TEST_SECRET,
    audit_rows,
    last4,
    open_session,
    order_with_status,
    verified_session,
    wrong4,
)

from backend.app.services.sessions import hash_token

RAHIM_ORDER = "DB-10234"
NUSRAT_PACKED = "DB-10240"


# --- sessions -------------------------------------------------------------------------------


async def test_session_requires_the_shared_secret(client):
    for headers in ({}, {"X-Agent-Secret": "wrong"}):
        r = await client.post("/agent/v1/sessions", json={}, headers=headers)
        assert r.status_code == 401
        assert r.json()["code"] == "UNAUTHORIZED"


async def test_session_rejects_bad_input(client):
    r = await client.post(
        "/agent/v1/sessions", json={"channel": "fax"}, headers={"X-Agent-Secret": TEST_SECRET}
    )
    assert r.status_code == 422
    assert r.json()["code"] == "INVALID_INPUT"


async def test_session_stores_only_a_token_hash(client, aconn):
    headers = await open_session(client)
    token = headers["Authorization"].split()[1]
    stored = await aconn.fetchval("select token_hash from call_sessions order by started_at desc")
    assert stored == hash_token(token) and stored != token


# --- verify_caller --------------------------------------------------------------------------


async def test_verify_success_sets_basic_level(client, aconn):
    headers = await open_session(client)
    r = await client.post(
        "/agent/v1/verify",
        json={"order_id": RAHIM_ORDER, "phone_last4": await last4(aconn, RAHIM_ORDER)},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json() == {"verified": True, "attempts_left": 3, "locked": False}
    row = await aconn.fetchrow(
        "select verified_order_id, verification_level::text from call_sessions "
        "order by started_at desc limit 1"
    )
    assert tuple(row) == (RAHIM_ORDER, "basic")


async def test_verify_accepts_bangla_digits_and_loose_order_id(client, aconn):
    headers = await open_session(client)
    bn = (await last4(aconn, RAHIM_ORDER)).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
    r = await client.post(
        "/agent/v1/verify", json={"order_id": "ডিবি ১০২৩৪", "phone_last4": bn}, headers=headers
    )
    assert r.json()["verified"] is True


async def test_verify_bad_input_is_rejected_and_audited(client, aconn):
    headers = await open_session(client)
    for body in (
        {"order_id": RAHIM_ORDER},
        {"order_id": "DB-1", "phone_last4": "1234"},
        {"order_id": RAHIM_ORDER, "phone_last4": "12a4"},
        None,
        [1, 2],
    ):
        r = await client.post("/agent/v1/verify", json=body, headers=headers)
        assert r.status_code == 422, body
        assert r.json()["code"] == "INVALID_INPUT"
        assert r.json()["say_bn"]
    statuses = [row["result_status"] for row in await audit_rows(aconn, "verify_caller")]
    assert statuses == ["INVALID_INPUT"] * 5


async def test_verify_without_a_valid_token_is_unauthorized_and_audited(client, aconn):
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        r = await client.post(
            "/agent/v1/verify",
            json={"order_id": RAHIM_ORDER, "phone_last4": "1234"},
            headers=headers,
        )
        assert r.status_code == 401
    rows = await audit_rows(aconn, "verify_caller")
    assert [(r["result_status"], r["session_id"]) for r in rows] == [("UNAUTHORIZED", None)] * 2


async def test_ended_session_is_unauthorized(client, aconn):
    headers = await open_session(client)
    await aconn.execute("update call_sessions set status = 'ended'")
    r = await client.get("/agent/v1/order", headers=headers)
    assert r.status_code == 401


async def test_phone_digits_never_reach_the_audit_log(client, aconn):
    headers = await open_session(client)
    right = await last4(aconn, RAHIM_ORDER)
    await client.post(
        "/agent/v1/verify", json={"order_id": RAHIM_ORDER, "phone_last4": right}, headers=headers
    )
    (row,) = await audit_rows(aconn, "verify_caller")
    assert row["args_redacted"]["phone_last4"] == "•" * 4
    assert row["args_redacted"]["order_id"] == RAHIM_ORDER


async def test_wrong_phone_counts_down_attempts(client, aconn):
    headers = await open_session(client)
    bad = wrong4(await last4(aconn, RAHIM_ORDER))
    left = []
    for _ in range(2):
        r = await client.post(
            "/agent/v1/verify", json={"order_id": RAHIM_ORDER, "phone_last4": bad}, headers=headers
        )
        assert r.status_code == 200
        left.append(r.json()["attempts_left"])
    assert left == [2, 1]


async def test_three_failures_lock_the_order_across_sessions(client, aconn):
    bad = wrong4(await last4(aconn, RAHIM_ORDER))
    # Spread over two sessions: the lock counts per order, not per session.
    s1, s2 = await open_session(client), await open_session(client)
    for headers in (s1, s1, s2):
        r = await client.post(
            "/agent/v1/verify", json={"order_id": RAHIM_ORDER, "phone_last4": bad}, headers=headers
        )
    assert r.json() == {"verified": False, "attempts_left": 0, "locked": True}

    # Even the right digits are refused while locked, from a brand-new session.
    s3 = await open_session(client)
    r = await client.post(
        "/agent/v1/verify",
        json={"order_id": RAHIM_ORDER, "phone_last4": await last4(aconn, RAHIM_ORDER)},
        headers=s3,
    )
    assert r.status_code == 423 and r.json()["code"] == "ORDER_LOCKED"
    events = await aconn.fetch(
        "select actor_type::text from order_events where order_id = $1 "
        "and event = 'verification_locked'",
        RAHIM_ORDER,
    )
    assert [e["actor_type"] for e in events] == ["system"]


async def test_session_cap_stops_probing_many_orders(client):
    headers = await open_session(client)
    for oid in ("DB-99991", "DB-99992", "DB-99993"):
        r = await client.post(
            "/agent/v1/verify", json={"order_id": oid, "phone_last4": "1234"}, headers=headers
        )
        # A missing order answers exactly like a wrong phone: no enumeration.
        assert r.status_code == 200 and r.json()["verified"] is False
    r = await client.post(
        "/agent/v1/verify", json={"order_id": "DB-99994", "phone_last4": "1234"}, headers=headers
    )
    assert r.status_code == 429 and r.json()["code"] == "VERIFY_ATTEMPTS_EXCEEDED"


async def test_success_resets_the_order_failure_window(client, aconn):
    bad = wrong4(await last4(aconn, RAHIM_ORDER))
    s1 = await open_session(client)
    for _ in range(2):
        await client.post(
            "/agent/v1/verify", json={"order_id": RAHIM_ORDER, "phone_last4": bad}, headers=s1
        )
    await verified_session(client, aconn, RAHIM_ORDER)
    s2 = await open_session(client)
    r = await client.post(
        "/agent/v1/verify", json={"order_id": RAHIM_ORDER, "phone_last4": bad}, headers=s2
    )
    assert r.json() == {"verified": False, "attempts_left": 2, "locked": False}


async def test_a_verified_session_cannot_switch_orders(client, aconn):
    headers = await verified_session(client, aconn, RAHIM_ORDER)
    other = NUSRAT_PACKED
    r = await client.post(
        "/agent/v1/verify",
        json={"order_id": other, "phone_last4": await last4(aconn, other)},
        headers=headers,
    )
    assert r.status_code == 409 and r.json()["code"] == "ALREADY_VERIFIED"


# --- get_order_status -----------------------------------------------------------------------


async def test_order_status_for_the_verified_order(client, aconn):
    headers = await verified_session(client, aconn, RAHIM_ORDER)
    r = await client.get("/agent/v1/order", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["order_id"] == RAHIM_ORDER
    assert body["status"] == "shipped" and body["courier_status"] == "out_for_delivery"
    assert body["items"] and set(body["items"][0]) == {"product_id", "name_bn", "name_en", "qty"}


async def test_order_status_requires_verification(client):
    headers = await open_session(client)
    r = await client.get("/agent/v1/order", headers=headers)
    assert r.status_code == 403 and r.json()["code"] == "NOT_VERIFIED"


async def test_order_status_rejects_an_order_id_argument(client, aconn):
    headers = await verified_session(client, aconn, RAHIM_ORDER)
    # GET carries no body; the in-process path must also refuse a smuggled order id.
    from backend.app.services.sessions import authenticate
    from backend.app.services.tools import run_tool

    session = await authenticate(aconn, headers["Authorization"].split()[1])
    other = await order_with_status(aconn, "delivered")
    outcome = await run_tool(aconn, session, "get_order_status", {"order_id": other})
    assert outcome.status_code == 422 and outcome.code == "INVALID_INPUT"


async def test_order_status_unauthorized(client):
    r = await client.get("/agent/v1/order")
    assert r.status_code == 401


async def test_a_clean_verification_does_not_touch_the_order_row(client, aconn):
    before = await aconn.fetchval("select updated_at from orders where id = $1", RAHIM_ORDER)
    await verified_session(client, aconn, RAHIM_ORDER)
    after = await aconn.fetchval("select updated_at from orders where id = $1", RAHIM_ORDER)
    assert after == before  # no spurious "order changed" event in the admin panel
