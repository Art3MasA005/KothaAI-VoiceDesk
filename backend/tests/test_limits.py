"""Abuse and cost guards (S10, S14): session caps, rate limits, CORS, sanitized agent text."""

from types import SimpleNamespace

import httpx
from agent_helpers import TEST_SECRET, open_session, order_with_status, verified_session

from backend.app.config import Settings, get_settings
from backend.app.services.limits import (
    MAX_CHAT_MESSAGES,
    MAX_TOOL_CALLS_PER_SESSION,
    RateLimiter,
    client_ip,
    default_limiters,
)
from backend.app.services.output import sanitize_agent_text

LIVEKIT = {
    "livekit_url": "wss://example.livekit.cloud",
    "livekit_api_key": "APIkeyForTests",
    "livekit_api_secret": "a-test-secret-that-is-long-enough-for-hs256-signing",
}


def use_settings(client, **values):
    client._transport.app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, agent_shared_secret=TEST_SECRET, **values
    )


# --- rate limiter and client IP -------------------------------------------------------------


def test_rate_limiter_sliding_window():
    now = [0.0]
    limiter = RateLimiter(limit=2, window=10, clock=lambda: now[0])
    assert limiter.allow("a") and limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")  # keys are independent
    now[0] = 10.0
    assert limiter.allow("a")  # the oldest hit left the window


def test_rate_limits_can_be_switched_off_for_local_testing():
    off = default_limiters(enabled=False)["voice_token"]
    assert all(off.allow("127.0.0.1") for _ in range(100))
    on = default_limiters()["voice_token"]
    assert sum(on.allow("127.0.0.1") for _ in range(100)) == 5


def test_client_ip_trusts_forwarded_for_only_when_configured():
    request = SimpleNamespace(
        headers={"x-forwarded-for": "203.0.113.9, 10.0.0.1"},
        client=SimpleNamespace(host="10.0.0.1"),
    )
    assert client_ip(request, trust_proxy=False) == "10.0.0.1"  # a client can forge the header
    assert client_ip(request, trust_proxy=True) == "203.0.113.9"


# --- tool-call cap and call length ----------------------------------------------------------


async def test_a_session_gets_at_most_the_capped_number_of_tool_calls(client, aconn):
    headers = await open_session(client)
    sid = await aconn.fetchval("select id from call_sessions order by started_at desc limit 1")
    await aconn.execute(
        "insert into tool_calls (session_id, tool, result_status) "
        "select $1, 'get_order_status', 'ok' from generate_series(1, $2)",
        sid,
        MAX_TOOL_CALLS_PER_SESSION,
    )
    r = await client.post("/agent/v1/handoff", json={"reason": "help"}, headers=headers)
    assert r.status_code == 429 and r.json()["code"] == "SESSION_LIMIT"
    assert await aconn.fetchval("select count(*) from tickets") == 0


async def test_voice_tools_stop_after_the_call_length_limit(client, aconn):
    oid = await order_with_status(aconn, "pending_cod")
    headers = await verified_session(client, aconn, oid)
    await aconn.execute("update call_sessions set started_at = now() - interval '9 minutes'")
    r = await client.post(
        "/agent/v1/actions/prepare", json={"type": "confirm_cod"}, headers=headers
    )
    assert r.status_code == 429 and r.json()["code"] == "SESSION_LIMIT"


async def test_chat_sessions_have_no_call_length_limit(client, aconn):
    headers = await open_session(client, channel="chat")
    await aconn.execute("update call_sessions set started_at = now() - interval '30 minutes'")
    r = await client.post("/agent/v1/handoff", json={"reason": "help"}, headers=headers)
    assert r.status_code == 200


# --- rate limits on the public entry points -------------------------------------------------


async def test_voice_token_is_rate_limited_per_ip(client):
    use_settings(client, **LIVEKIT)
    codes = [(await client.post("/voice/token")).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


async def test_chat_sessions_are_rate_limited_per_ip(client):
    codes = [(await client.post("/chat/sessions")).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


async def test_chat_message_cap_per_session(client, aconn, llm):
    await client.post("/chat/sessions")
    sid = await aconn.fetchval("select id from call_sessions where channel = 'chat'")
    await aconn.execute(
        "insert into transcripts (session_id, turn_index, speaker, text_redacted) "
        "select $1, g, 'customer', 'x' from generate_series(1, $2) g",
        sid,
        MAX_CHAT_MESSAGES,
    )
    r = await client.post("/chat/messages", json={"text": "আরেকটা"})
    assert r.status_code == 429 and r.json()["code"] == "SESSION_LIMIT"


async def test_chat_messages_are_rate_limited(client, llm):
    await client.post("/chat/sessions")
    codes = [
        (await client.post("/chat/messages", json={"text": "hi"})).status_code for _ in range(21)
    ]
    assert codes[:20] == [200] * 20 and codes[20] == 429


# --- CORS -----------------------------------------------------------------------------------


async def test_cors_allows_only_configured_origins(monkeypatch):
    from backend.app import main as main_module

    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: Settings(_env_file=None, cors_origins="https://shop.example"),
    )
    app = main_module.create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as c:
        ok = await c.get("/health", headers={"Origin": "https://shop.example"})
        evil = await c.get("/health", headers={"Origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "https://shop.example"
    assert "access-control-allow-origin" not in evil.headers


# --- sanitized agent text -------------------------------------------------------------------


def test_sanitize_strips_markup_and_foreign_links():
    text = "<script>alert(1)</script>দেখুন https://evil.example/x আর www.phish.example"
    assert sanitize_agent_text(text, "deshibazar.example") == (
        "alert(1)দেখুন [link removed] আর [link removed]"
    )


def test_sanitize_keeps_links_to_the_shop():
    text = "রিটার্ন নীতি: https://deshibazar.example/returns ও https://help.deshibazar.example"
    assert sanitize_agent_text(text, "deshibazar.example") == text


def test_sanitize_without_a_shop_domain_removes_every_link():
    assert sanitize_agent_text("go to https://a.example", "") == "go to [link removed]"


async def test_chat_reply_is_sanitized_before_it_is_stored_and_sent(client, aconn, llm):
    from fakes import say

    await client.post("/chat/sessions")
    llm.rounds = [say("জি। দেখুন https://evil.example/pay")]
    r = await client.post("/chat/messages", json={"text": "লিংক দাও"})
    assert '"text": "জি। দেখুন [link removed]"' in r.text  # the final `done` event
    stored = await aconn.fetchval(
        "select text_redacted from transcripts where speaker = 'agent' order by turn_index desc"
    )
    assert "evil.example" not in stored
