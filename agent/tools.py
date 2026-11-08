"""Thin HTTP client to the backend's /agent/v1 tools. No logic here: the backend decides."""

from __future__ import annotations

from typing import Any

import httpx

from agent_core.executor import ToolResult

# Tool name -> (method, path). Mirrors backend/app/api/agent.py.
ROUTES: dict[str, tuple[str, str]] = {
    "verify_caller": ("POST", "/agent/v1/verify"),
    "get_order_status": ("GET", "/agent/v1/order"),
    "search_knowledge": ("POST", "/agent/v1/kb/search"),
    "search_products": ("POST", "/agent/v1/shop/products"),
    "get_offers": ("GET", "/agent/v1/shop/offers"),
    "prepare_action": ("POST", "/agent/v1/actions/prepare"),
    "commit_action": ("POST", "/agent/v1/actions/commit"),
    "request_otp": ("POST", "/agent/v1/otp/request"),
    "verify_otp": ("POST", "/agent/v1/otp/verify"),
    "request_approval": ("POST", "/agent/v1/approvals"),
    "request_human": ("POST", "/agent/v1/handoff"),
}

UNKNOWN_TOOL = {
    "code": "INVALID_INPUT",
    "say_bn": "দুঃখিত, এটা আমি করতে পারি না।",
    "say_en": "Sorry, I can't do that.",
}


BACKEND_ERROR = {
    "code": "INTERNAL_ERROR",
    "say_bn": "দুঃখিত, একটা সমস্যা হয়েছে। একটু পরে আবার চেষ্টা করবেন?",
    "say_en": "Sorry, something went wrong. Could you try again in a moment?",
}


async def open_session(
    client: httpx.AsyncClient, secret: str, channel: str = "voice", **extra: Any
) -> str:
    """Open an agent session and return its bearer token."""
    r = await client.post(
        "/agent/v1/sessions", json={"channel": channel, **extra}, headers={"X-Agent-Secret": secret}
    )
    r.raise_for_status()
    return r.json()["token"]


class HttpToolExecutor:
    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}

    async def call(self, name: str, args: Any) -> ToolResult:
        route = ROUTES.get(name)
        if route is None:  # the model invented a tool; never forward it anywhere
            return ToolResult(ok=False, body=UNKNOWN_TOOL)
        method, path = route
        if method == "GET":
            r = await self.client.get(path, headers=self.headers)
        else:
            r = await self.client.post(path, json=args, headers=self.headers)
        try:
            body = r.json()
        except ValueError:  # a proxy or crash page instead of our JSON
            return ToolResult(ok=False, body=BACKEND_ERROR)
        return ToolResult(ok=r.is_success, body=body)

    async def post_turn(self, speaker: str, text: str, latency: dict[str, int]) -> None:
        """Store one finished turn (redacted by the backend) with its latency numbers."""
        r = await self.client.post(
            "/agent/v1/transcript",
            json={"speaker": speaker, "text": text, "latency": latency},
            headers=self.headers,
        )
        r.raise_for_status()

    async def end_session(self) -> None:
        r = await self.client.post("/agent/v1/sessions/end", headers=self.headers)
        r.raise_for_status()
