"""Admin decides an approval request (PRD F8, S11, S13): only an admin, only once, and the
decision reaches the shop as an order_events row plus a queued email, never as an order change."""

import uuid

import httpx
import pytest
from agent_helpers import order_with_status, verified_session

from backend.app.api.admin import get_token_verifier
from backend.app.config import Settings
from backend.app.models.admin import StaffUser
from backend.app.services.postprocess import enrich_for_delivery
from backend.app.services.staff_auth import supabase_verifier

ADMIN = StaffUser(id=uuid.uuid4(), role="admin")
VIEWER = StaffUser(id=uuid.uuid4(), role="viewer")
TOKENS = {"admin-token": ADMIN, "viewer-token": VIEWER}


@pytest.fixture(autouse=True)
def staff(client):
    async def verify(token):
        return TOKENS.get(token)

    client.app.dependency_overrides[get_token_verifier] = lambda: verify


def as_(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def pending_refund(client, aconn) -> tuple[str, str]:
    oid = await order_with_status(aconn, "delivered")
    headers = await verified_session(client, aconn, oid)
    r = await client.post(
        "/agent/v1/approvals", json={"type": "refund", "reason": "ভাঙা"}, headers=headers
    )
    # Seeded orders already have events (some by admins); count only what happens from here on.
    await aconn.execute(
        "create temp table mark on commit drop as select max(id) as id from order_events"
    )
    return oid, r.json()["request_id"]


async def decide(client, request_id, token="admin-token", **body):
    return await client.post(
        f"/admin/v1/approvals/{request_id}/decision", json=body, headers=as_(token)
    )


async def state(aconn, oid):
    order = dict(await aconn.fetchrow("select * from orders where id = $1", oid))
    events = await aconn.fetch(
        "select actor_type::text, actor_id, event, after from order_events "
        "where order_id = $1 and id > (select id from mark) order by id",
        oid,
    )
    queued = await aconn.fetch(
        "select payload from outbound_events where event_type = 'approval.decided'"
    )
    return order, [dict(e) for e in events], [q["payload"] for q in queued]


@pytest.mark.parametrize(("decision", "status"), [("approve", "approved"), ("reject", "rejected")])
async def test_admin_decides_and_only_an_event_and_an_email_follow(client, aconn, decision, status):
    oid, rid = await pending_refund(client, aconn)
    order_before, _, _ = await state(aconn, oid)

    r = await decide(client, rid, decision=decision)

    assert r.status_code == 200, r.text
    assert r.json()["status"] == status and r.json()["order_id"] == oid
    row = await aconn.fetchrow("select status, decided_by from approval_requests where id=$1", rid)
    assert (row["status"], row["decided_by"]) == (status, ADMIN.id)
    order_after, events, queued = await state(aconn, oid)
    assert order_after == order_before  # S13: money fields are not touched by the mock shop
    assert [(e["actor_type"], e["actor_id"], e["event"]) for e in events] == [
        ("admin", str(ADMIN.id), f"refund_{status}")
    ]
    (payload,) = queued
    assert payload["status"] == status and payload["order_id"] == oid
    assert "to_email" not in payload  # looked up at send time, never stored


async def test_a_decision_cannot_be_made_twice(client, aconn):
    oid, rid = await pending_refund(client, aconn)
    assert (await decide(client, rid, decision="approve")).status_code == 200
    r = await decide(client, rid, decision="reject")
    assert r.status_code == 409 and r.json()["code"] == "APPROVAL_ALREADY_DECIDED"
    assert await aconn.fetchval("select status from approval_requests where id=$1", rid) == (
        "approved"
    )
    _, events, queued = await state(aconn, oid)
    assert len(events) == 1 and len(queued) == 1


async def test_unknown_request(client):
    r = await decide(client, uuid.uuid4(), decision="approve")
    assert r.status_code == 404 and r.json()["code"] == "APPROVAL_NOT_FOUND"


async def test_bad_input_changes_nothing(client, aconn):
    oid, rid = await pending_refund(client, aconn)
    for request_id, body in [
        ("not-a-uuid", {"decision": "approve"}),
        (rid, {}),
        (rid, {"decision": "maybe"}),
        (rid, {"decision": "approve", "amount_bdt": 1}),  # the amount is the agent's, fixed
        (rid, {"decision": "approve", "decided_by": str(uuid.uuid4())}),
    ]:
        r = await decide(client, request_id, **body)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", body
    assert await aconn.fetchval("select status from approval_requests where id=$1", rid) == (
        "pending"
    )
    _, events, queued = await state(aconn, oid)
    assert events == [] and queued == []


async def test_only_a_signed_in_admin_may_decide(client, aconn):
    oid, rid = await pending_refund(client, aconn)
    no_token = await client.post(
        f"/admin/v1/approvals/{rid}/decision", json={"decision": "approve"}
    )
    assert no_token.status_code == 401 and no_token.json()["code"] == "STAFF_UNAUTHORIZED"
    unknown = await decide(client, rid, token="stolen-or-expired", decision="approve")
    assert unknown.status_code == 401
    viewer = await decide(client, rid, token="viewer-token", decision="approve")
    assert viewer.status_code == 403 and viewer.json()["code"] == "STAFF_FORBIDDEN"
    # The role check comes before input checks, so a viewer learns nothing from bad input either.
    viewer_bad = await decide(client, "not-a-uuid", token="viewer-token", decision="x")
    assert viewer_bad.status_code == 403
    # An agent session token is not a staff token.
    agent_headers = await verified_session(client, aconn, oid)
    r = await client.post(
        f"/admin/v1/approvals/{rid}/decision", json={"decision": "approve"}, headers=agent_headers
    )
    assert r.status_code == 401
    assert await aconn.fetchval("select status from approval_requests where id=$1", rid) == (
        "pending"
    )


async def test_the_decision_email_goes_to_the_customer_on_file(aconn):
    oid = await order_with_status(aconn, "delivered")
    data = {"order_id": oid, "type": "refund", "amount_bdt": 500, "status": "approved"}
    enriched = await enrich_for_delivery(aconn, "approval.decided", data)
    email = await aconn.fetchval(
        "select c.email from orders o join customers c on c.id = o.customer_id where o.id = $1",
        oid,
    )
    assert enriched == {**data, "to_email": email}


# --- the Supabase Auth check ------------------------------------------------------------------

AUTH_SETTINGS = Settings(
    _env_file=None, supabase_url="https://project.supabase.co", supabase_anon_key="anon"
)


def supabase_answering(status: int, body: dict | None = None, seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body or {})

    return httpx.MockTransport(handler)


async def test_supabase_user_with_a_staff_role_is_accepted():
    seen: list[httpx.Request] = []
    uid = str(uuid.uuid4())
    transport = supabase_answering(200, {"id": uid, "app_metadata": {"role": "admin"}}, seen)
    user = await supabase_verifier(AUTH_SETTINGS, transport)("tok")
    assert user == StaffUser(id=uid, role="admin")
    (req,) = seen
    assert str(req.url) == "https://project.supabase.co/auth/v1/user"
    assert req.headers["authorization"] == "Bearer tok" and req.headers["apikey"] == "anon"


@pytest.mark.parametrize(
    "transport",
    [
        supabase_answering(200, {"id": str(uuid.uuid4()), "app_metadata": {}}),  # a customer
        supabase_answering(200, {"id": str(uuid.uuid4()), "app_metadata": {"role": "owner"}}),
        # A role in user_metadata is user-editable, so it must not count.
        supabase_answering(200, {"id": str(uuid.uuid4()), "user_metadata": {"role": "admin"}}),
        supabase_answering(401, {"msg": "invalid JWT"}),
    ],
)
async def test_everything_else_is_not_staff(transport):
    assert await supabase_verifier(AUTH_SETTINGS, transport)("tok") is None


async def test_fails_closed_without_config_token_or_network():
    seen: list[httpx.Request] = []
    ok = supabase_answering(200, {"id": str(uuid.uuid4()), "app_metadata": {"role": "admin"}}, seen)
    assert await supabase_verifier(Settings(_env_file=None), ok)("tok") is None
    assert await supabase_verifier(AUTH_SETTINGS, ok)(None) is None
    assert seen == []  # nothing was even asked

    def down(_request):
        raise httpx.ConnectError("unreachable")

    assert await supabase_verifier(AUTH_SETTINGS, httpx.MockTransport(down))("tok") is None
