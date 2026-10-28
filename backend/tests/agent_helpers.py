"""Shared helpers for the /agent/v1 tests."""

from __future__ import annotations

import httpx

TEST_SECRET = "test-agent-secret"


async def open_session(client: httpx.AsyncClient, channel: str = "voice") -> dict[str, str]:
    """Open a session and return the Authorization header for it."""
    r = await client.post(
        "/agent/v1/sessions", json={"channel": channel}, headers={"X-Agent-Secret": TEST_SECRET}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def last4(aconn, order_id: str) -> str:
    phone = await aconn.fetchval(
        "select c.phone from orders o join customers c on c.id = o.customer_id where o.id = $1",
        order_id,
    )
    return phone[-4:]


def wrong4(right: str) -> str:
    return "9999" if right != "9999" else "8888"


async def order_with_status(aconn, status: str) -> str:
    return await aconn.fetchval(
        "select id from orders where status = $1::order_status order by id limit 1", status
    )


async def verified_session(client, aconn, order_id: str) -> dict[str, str]:
    headers = await open_session(client)
    r = await client.post(
        "/agent/v1/verify",
        json={"order_id": order_id, "phone_last4": await last4(aconn, order_id)},
        headers=headers,
    )
    assert r.json()["verified"] is True, r.text
    return headers


async def audit_rows(aconn, tool: str | None = None) -> list:
    sql = "select tool, result_status, args_redacted, session_id from tool_calls"
    if tool:
        return await aconn.fetch(sql + " where tool = $1 order by id", tool)
    return await aconn.fetch(sql + " order by id")
