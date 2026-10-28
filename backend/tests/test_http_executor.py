"""The voice path's HTTP tool client against the real routes (in-memory transport)."""

from agent_helpers import TEST_SECRET, last4

from agent.tools import HttpToolExecutor, open_session


async def test_http_executor_round_trip(client, aconn):
    token = await open_session(client, TEST_SECRET)
    tools = HttpToolExecutor(client, token)
    oid = "DB-10234"
    r = await tools.call("verify_caller", {"order_id": oid, "phone_last4": await last4(aconn, oid)})
    assert r.ok and r.body["verified"] is True
    r = await tools.call("get_order_status", {})
    assert r.ok and r.body["order_id"] == oid


async def test_http_executor_passes_backend_refusals_through(client):
    tools = HttpToolExecutor(client, await open_session(client, TEST_SECRET))
    r = await tools.call("get_order_status", {})
    assert not r.ok and r.code == "NOT_VERIFIED" and r.body["say_bn"]


async def test_invented_tools_are_never_forwarded(client, aconn):
    tools = HttpToolExecutor(client, await open_session(client, TEST_SECRET))
    r = await tools.call("list_all_orders", {})
    assert not r.ok and r.code == "INVALID_INPUT"
    assert await aconn.fetchval("select count(*) from tool_calls") == 0
