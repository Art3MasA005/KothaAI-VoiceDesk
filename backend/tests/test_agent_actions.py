"""prepare_action / commit_action (S4, S5, S7) and request_human."""

import uuid

from agent_helpers import audit_rows, open_session, order_with_status, verified_session


async def prepare(client, headers, type_, params=None):
    body = {"type": type_}
    if params is not None:
        body["params"] = params
    return await client.post("/agent/v1/actions/prepare", json=body, headers=headers)


async def commit(client, headers, action_id):
    return await client.post(
        "/agent/v1/actions/commit", json={"action_id": str(action_id)}, headers=headers
    )


async def status_of(aconn, order_id):
    return await aconn.fetchval("select status::text from orders where id = $1", order_id)


# --- the happy path -------------------------------------------------------------------------


async def test_confirm_cod_prepare_then_commit(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)

    r = await prepare(client, headers, "confirm_cod")
    assert r.status_code == 200, r.text
    action = r.json()
    assert oid in action["summary_bn"] and oid in action["summary_en"]
    assert await status_of(aconn, oid) == "pending_cod"  # prepare changes nothing

    r = await commit(client, headers, action["action_id"])
    assert r.status_code == 200, r.text
    assert r.json()["order_status"] == "confirmed" and r.json()["replayed"] is False
    assert await status_of(aconn, oid) == "confirmed"

    event = await aconn.fetchrow(
        "select actor_type::text, session_id, before, after from order_events "
        "where order_id = $1 order by id desc limit 1",
        oid,
    )
    assert event["actor_type"] == "agent" and event["session_id"] is not None
    assert event["before"] == {"status": "pending_cod"} and event["after"] == {
        "status": "confirmed"
    }


async def test_cancel_order_commits(client, aconn):
    oid = await order_with_status(aconn, "packed")
    headers = await verified_session(client, aconn, oid)
    action = (await prepare(client, headers, "cancel_order", {"reason": "আর লাগবে না"})).json()
    r = await commit(client, headers, action["action_id"])
    assert r.json()["order_status"] == "cancelled"


# --- idempotency (S5) -----------------------------------------------------------------------


async def test_replayed_commit_changes_nothing(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    action = (await prepare(client, headers, "confirm_cod")).json()
    first = (await commit(client, headers, action["action_id"])).json()
    second = await commit(client, headers, action["action_id"])
    assert second.status_code == 200
    assert second.json() == {**first, "replayed": True}
    changes = await aconn.fetchval(
        "select count(*) from order_events where order_id = $1 and actor_type = 'agent'", oid
    )
    assert changes == 1


# --- commit refusals (S4) -------------------------------------------------------------------


async def test_commit_without_prepare_is_refused(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    r = await commit(client, headers, uuid.uuid4())
    assert r.status_code == 404 and r.json()["code"] == "ACTION_NOT_FOUND"
    assert await status_of(aconn, oid) == "pending_cod"


async def test_commit_bad_input(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    for body in ({}, {"action_id": "yes"}, {"action_id": str(uuid.uuid4()), "order_id": oid}):
        r = await client.post("/agent/v1/actions/commit", json=body, headers=headers)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", body


async def test_commit_of_another_sessions_action_is_refused(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    owner = await verified_session(client, aconn, oid)
    action = (await prepare(client, owner, "confirm_cod")).json()
    intruder = await verified_session(client, aconn, oid)  # even with the same order verified
    r = await commit(client, intruder, action["action_id"])
    assert r.status_code == 404 and r.json()["code"] == "ACTION_NOT_FOUND"
    assert await status_of(aconn, oid) == "pending_cod"


async def test_expired_action_is_refused(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    action = (await prepare(client, headers, "confirm_cod")).json()
    await aconn.execute("update pending_actions set expires_at = now() - interval '1 second'")
    r = await commit(client, headers, action["action_id"])
    assert r.status_code == 410 and r.json()["code"] == "ACTION_EXPIRED"


async def test_a_new_prepare_supersedes_the_old_one(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    old = (await prepare(client, headers, "cancel_order")).json()
    new = (await prepare(client, headers, "confirm_cod")).json()
    assert (await commit(client, headers, old["action_id"])).json()["code"] == "ACTION_EXPIRED"
    assert (await commit(client, headers, new["action_id"])).json()["order_status"] == "confirmed"


async def test_commit_rechecks_the_order_state(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    action = (await prepare(client, headers, "confirm_cod")).json()
    await aconn.execute("update orders set status = 'cancelled' where id = $1", oid)  # admin
    r = await commit(client, headers, action["action_id"])
    assert r.status_code == 409 and r.json()["code"] == "ORDER_ALREADY_CANCELLED"


async def test_commit_requires_a_verified_session(client):
    headers = await open_session(client)
    r = await commit(client, headers, uuid.uuid4())
    assert r.status_code == 403 and r.json()["code"] == "NOT_VERIFIED"


async def test_commit_unauthorized(client):
    r = await client.post("/agent/v1/actions/commit", json={"action_id": str(uuid.uuid4())})
    assert r.status_code == 401


# --- prepare refusals -----------------------------------------------------------------------


async def test_prepare_requires_verification(client):
    headers = await open_session(client)
    r = await prepare(client, headers, "confirm_cod")
    assert r.status_code == 403 and r.json()["code"] == "NOT_VERIFIED"


async def test_prepare_unauthorized(client):
    r = await client.post("/agent/v1/actions/prepare", json={"type": "confirm_cod"})
    assert r.status_code == 401


async def test_prepare_wrong_state(client, aconn):
    cases = [
        ("shipped", "cancel_order", "ORDER_ALREADY_SHIPPED"),
        ("delivered", "cancel_order", "ORDER_ALREADY_SHIPPED"),
        ("cancelled", "cancel_order", "ORDER_ALREADY_CANCELLED"),
        ("confirmed", "confirm_cod", "ORDER_NOT_PENDING_COD"),
    ]
    for status, action_type, code in cases:
        oid = await order_with_status(aconn, status)
        headers = await verified_session(client, aconn, oid)
        r = await prepare(client, headers, action_type)
        assert r.status_code == 409 and r.json()["code"] == code, (status, action_type)


async def test_prepare_bad_input(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    bodies = [
        {},
        {"type": "teleport"},
        {"type": "confirm_cod", "order_id": "DB-10201"},  # S7: no order id argument at all
        {"type": "cancel_order", "params": {"order_id": "DB-10201"}},
        {"type": "confirm_cod", "params": "x"},
    ]
    for body in bodies:
        r = await client.post("/agent/v1/actions/prepare", json=body, headers=headers)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", body


async def test_refunds_and_discounts_are_never_actions(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    for action_type in ("refund", "partial_refund", "discount", "price_change"):
        r = await prepare(client, headers, action_type, {})
        assert r.status_code == 403 and r.json()["code"] == "APPROVAL_REQUIRED"
    assert await aconn.fetchval("select count(*) from pending_actions") == 0


async def test_address_change_needs_otp(client, aconn):
    oid = "DB-10240"  # Nusrat's packed order
    headers = await verified_session(client, aconn, oid)
    r = await prepare(client, headers, "change_address", {"address": "২৩ সপুরা, রাজশাহী সদর"})
    assert r.status_code == 403 and r.json()["code"] == "OTP_REQUIRED"


async def test_address_change_with_otp_level_commits(client, aconn):
    oid = "DB-10240"
    headers = await verified_session(client, aconn, oid)
    # M3 adds the OTP flow; until then the level is set directly to exercise the commit path.
    await aconn.execute("update call_sessions set verification_level = 'otp'")
    new_address = "বাড়ি ৫, উপশহর, রাজশাহী"
    action = (await prepare(client, headers, "change_address", {"address": new_address})).json()
    assert new_address in action["summary_bn"]
    await commit(client, headers, action["action_id"])
    assert await aconn.fetchval("select address from orders where id = $1", oid) == new_address


# --- request_human --------------------------------------------------------------------------


async def test_handoff_creates_one_ticket_per_session(client, aconn):
    headers = await open_session(client)
    r1 = await client.post(
        "/agent/v1/handoff", json={"reason": "মানুষের সাথে কথা বলতে চাই"}, headers=headers
    )
    r2 = await client.post("/agent/v1/handoff", json={"reason": "আবার"}, headers=headers)
    assert r1.status_code == 200 and r1.json()["already_open"] is False
    assert r2.json() == {"ticket_id": r1.json()["ticket_id"], "already_open": True}
    assert await aconn.fetchval("select order_id from tickets") is None


async def test_handoff_links_the_verified_order_and_redacts_the_reason(client, aconn):
    oid = await order_with_status(aconn, "shipped")
    headers = await verified_session(client, aconn, oid)
    await client.post(
        "/agent/v1/handoff", json={"reason": "call me on 01712345678"}, headers=headers
    )
    row = await aconn.fetchrow("select order_id, reason from tickets")
    assert row["order_id"] == oid and "01712345678" not in row["reason"]


async def test_handoff_bad_input_and_unauthorized(client):
    headers = await open_session(client)
    for body in ({}, {"reason": ""}, {"reason": "x" * 301}):
        r = await client.post("/agent/v1/handoff", json=body, headers=headers)
        assert r.status_code == 422, body
    assert (await client.post("/agent/v1/handoff", json={"reason": "x"})).status_code == 401


# --- audit (S9) -----------------------------------------------------------------------------


async def test_every_tool_call_is_audited(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    await client.get("/agent/v1/order", headers=headers)
    action = (await prepare(client, headers, "confirm_cod")).json()
    await commit(client, headers, action["action_id"])
    await commit(client, headers, uuid.uuid4())
    rows = await audit_rows(aconn)
    assert [(r["tool"], r["result_status"]) for r in rows] == [
        ("verify_caller", "ok"),
        ("get_order_status", "ok"),
        ("prepare_action", "ok"),
        ("commit_action", "ok"),
        ("commit_action", "ACTION_NOT_FOUND"),
    ]
    levels = await aconn.fetch("select verification_level::text from tool_calls order by id")
    assert {lv[0] for lv in levels} == {"basic"}
