"""request_approval (PRD F8, S13): an approval request never changes the order."""

from agent_helpers import open_session, order_with_status, verified_session


async def ask(client, headers, **body):
    return await client.post("/agent/v1/approvals", json=body, headers=headers)


async def order_snapshot(aconn, oid):
    row = await aconn.fetchrow("select * from orders where id = $1", oid)
    events = await aconn.fetchval("select count(*) from order_events where order_id = $1", oid)
    return dict(row), events


async def test_refund_request_is_pending_and_changes_nothing(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    before = await order_snapshot(aconn, oid)
    r = await ask(client, headers, type="refund", reason="পণ্যটা ভাঙা এসেছে")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending" and r.json()["already_pending"] is False
    row = await aconn.fetchrow("select * from approval_requests")
    total = await aconn.fetchval("select total_bdt from orders where id = $1", oid)
    assert (row["order_id"], row["type"], row["status"], row["amount_bdt"]) == (
        oid,
        "refund",
        "pending",
        total,
    )
    assert await order_snapshot(aconn, oid) == before  # S13: the order is untouched


async def test_full_refund_amount_is_always_the_order_total(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    await ask(client, headers, type="refund", amount_bdt=1, reason="x")
    total = await aconn.fetchval("select total_bdt from orders where id = $1", oid)
    assert await aconn.fetchval("select amount_bdt from approval_requests") == total


async def test_partial_refund_and_discount_keep_the_asked_amount(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    for type_ in ("partial_refund", "discount"):
        r = await ask(client, headers, type=type_, amount_bdt=50, reason="দেরিতে এসেছে")
        assert r.status_code == 200
    amounts = await aconn.fetch("select type, amount_bdt from approval_requests order by type")
    assert [(a["type"], a["amount_bdt"]) for a in amounts] == [
        ("discount", 50),
        ("partial_refund", 50),
    ]


async def test_asking_twice_does_not_stack_requests(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    first = (await ask(client, headers, type="refund", reason="a")).json()
    again = (await ask(client, headers, type="refund", reason="b")).json()
    assert again == {**first, "already_pending": True}
    assert await aconn.fetchval("select count(*) from approval_requests") == 1


async def test_amount_above_the_order_total_is_refused(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    total = await aconn.fetchval("select total_bdt from orders where id = $1", oid)
    r = await ask(client, headers, type="partial_refund", amount_bdt=total + 1, reason="x")
    assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT"


async def test_bad_input(client, aconn):
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    bad = [
        {"type": "free_money", "reason": "x"},
        {"type": "refund"},
        {"type": "refund", "reason": ""},
        {"type": "discount", "amount_bdt": -5, "reason": "x"},
        {"type": "refund", "reason": "x", "status": "approved"},  # cannot self-approve
        {"type": "refund", "reason": "x", "order_id": "DB-10201"},  # S7
    ]
    for body in bad:
        r = await client.post("/agent/v1/approvals", json=body, headers=headers)
        assert r.status_code == 422, body
    assert await aconn.fetchval("select count(*) from approval_requests") == 0


async def test_needs_verification_and_a_session(client):
    headers = await open_session(client)
    r = await ask(client, headers, type="refund", reason="x")
    assert r.status_code == 403 and r.json()["code"] == "NOT_VERIFIED"
    r = await client.post("/agent/v1/approvals", json={"type": "refund", "reason": "x"})
    assert r.status_code == 401
