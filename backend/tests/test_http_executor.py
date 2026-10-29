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


async def test_a_non_json_backend_reply_becomes_a_tool_error():
    import httpx

    def handler(request):
        return httpx.Response(502, text="<html>Bad Gateway</html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://x") as c:
        r = await HttpToolExecutor(c, "token").call("get_order_status", {})
    assert not r.ok and r.code == "INTERNAL_ERROR" and r.body["say_bn"]


async def test_unexpected_server_errors_still_answer_in_json(client, monkeypatch):
    from backend.app.services import tools

    async def boom(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(tools, "_execute", boom)
    token = await open_session(client, TEST_SECRET)
    transport = client._transport
    transport.raise_app_exceptions = False
    r = await client.get("/agent/v1/order", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL_ERROR"
