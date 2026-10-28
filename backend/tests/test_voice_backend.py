"""/voice/token and the worker's transcript endpoints."""

import jwt
from agent_helpers import TEST_SECRET, open_session

from agent.tools import HttpToolExecutor
from agent.tools import open_session as worker_open_session
from backend.app.config import Settings, get_settings

LIVEKIT = {
    "livekit_url": "wss://example.livekit.cloud",
    "livekit_api_key": "APIkeyForTests",
    "livekit_api_secret": "a-test-secret-that-is-long-enough-for-hs256-signing",
    "livekit_agent_name": "kothabot-test",
}


def use_settings(client, **values):
    client._transport.app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, agent_shared_secret=TEST_SECRET, **values
    )


# --- /voice/token ---------------------------------------------------------------------------


async def test_token_is_503_when_livekit_is_not_configured(client):
    r = await client.post("/voice/token")
    assert r.status_code == 503 and r.json()["code"] == "VOICE_NOT_CONFIGURED"


async def test_token_grants_one_room_and_dispatches_the_agent(client):
    use_settings(client, **LIVEKIT)
    r = await client.post("/voice/token")
    assert r.status_code == 200
    body = r.json()
    assert body["url"] == LIVEKIT["livekit_url"] and body["room"].startswith("call-")

    claims = jwt.decode(body["token"], LIVEKIT["livekit_api_secret"], algorithms=["HS256"])
    assert claims["iss"] == LIVEKIT["livekit_api_key"]
    video = claims["video"]
    assert video["room"] == body["room"] and video["roomJoin"] is True
    assert not video.get("roomAdmin") and not video.get("roomCreate")
    dispatches = claims["roomConfig"]["agents"]
    assert [d["agentName"] for d in dispatches] == ["kothabot-test"]
    assert claims["exp"] - claims["nbf"] <= 600  # short-lived (S12)


async def test_every_token_gets_a_fresh_room_and_identity(client):
    use_settings(client, **LIVEKIT)
    a, b = (await client.post("/voice/token")).json(), (await client.post("/voice/token")).json()
    assert a["room"] != b["room"]
    sub = lambda t: jwt.decode(t["token"], options={"verify_signature": False})["sub"]  # noqa: E731
    assert sub(a) != sub(b)


async def test_the_agent_credential_never_appears_in_the_token(client):
    use_settings(client, **LIVEKIT)
    token = (await client.post("/voice/token")).json()["token"]
    assert TEST_SECRET not in token


# --- /agent/v1/transcript -------------------------------------------------------------------


async def post_turn(client, headers, **body):
    return await client.post("/agent/v1/transcript", json=body, headers=headers)


async def test_transcript_stores_a_redacted_turn_with_latency(client, aconn):
    headers = await open_session(client)
    r = await post_turn(
        client,
        headers,
        speaker="agent",
        text="ঠিক আছে, 01712345678 নম্বরে জানাব।",
        latency={
            "eou_ms": 420,
            "stt_ms": 130,
            "llm_ttft_ms": 610,
            "tts_ttfb_ms": 250,
            "v2v_ms": 1310,
        },
    )
    assert r.status_code == 200
    row = await aconn.fetchrow(
        "select speaker, text_redacted, eou_ms, stt_ms, llm_ttft_ms, tts_ttfb_ms, v2v_ms "
        "from transcripts"
    )
    assert row["speaker"] == "agent" and "01712345678" not in row["text_redacted"]
    assert (row["eou_ms"], row["stt_ms"], row["llm_ttft_ms"]) == (420, 130, 610)
    assert (row["tts_ttfb_ms"], row["v2v_ms"]) == (250, 1310)


async def test_turns_are_numbered_in_order(client, aconn):
    headers = await open_session(client)
    for speaker in ("customer", "agent", "customer"):
        await post_turn(client, headers, speaker=speaker, text="হ্যালো")
    rows = await aconn.fetch("select turn_index, speaker from transcripts order by turn_index")
    assert [(r["turn_index"], r["speaker"]) for r in rows] == [
        (0, "customer"),
        (1, "agent"),
        (2, "customer"),
    ]


async def test_transcript_bad_input(client):
    headers = await open_session(client)
    bad = [
        {"speaker": "robot", "text": "x"},
        {"speaker": "agent", "text": ""},
        {"speaker": "agent", "text": "x" * 2001},
        {"speaker": "agent", "text": "x", "latency": {"v2v_ms": -5}},
        {"speaker": "agent", "text": "x", "latency": {"v2v_ms": 10**9}},
        {"speaker": "agent", "text": "x", "latency": {"surprise": 1}},
        {"speaker": "agent", "text": "x", "session_id": "someone-elses"},
    ]
    for body in bad:
        r = await client.post("/agent/v1/transcript", json=body, headers=headers)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", body


async def test_transcript_requires_a_valid_session(client):
    r = await client.post("/agent/v1/transcript", json={"speaker": "agent", "text": "x"})
    assert r.status_code == 401
    r = await client.post(
        "/agent/v1/transcript",
        json={"speaker": "agent", "text": "x"},
        headers={"Authorization": "Bearer nope"},
    )
    assert r.status_code == 401


async def test_transcript_is_capped_per_session(client, aconn):
    from backend.app.api.voice import MAX_TURNS_PER_SESSION

    headers = await open_session(client)
    sid = await aconn.fetchval("select id from call_sessions order by started_at desc limit 1")
    await aconn.execute(
        "insert into transcripts (session_id, turn_index, speaker, text_redacted) "
        "select $1, g, 'customer', 'x' from generate_series(0, $2 - 1) g",
        sid,
        MAX_TURNS_PER_SESSION,
    )
    r = await post_turn(client, headers, speaker="agent", text="one too many")
    assert r.status_code == 422


# --- ending a session -----------------------------------------------------------------------


async def test_ending_a_session_stops_its_token_working(client, aconn):
    token = await worker_open_session(client, TEST_SECRET, "voice", livekit_room="call-abc")
    worker = HttpToolExecutor(client, token)
    await worker.post_turn("customer", "হ্যালো", {})
    await worker.end_session()
    row = await aconn.fetchrow("select status, ended_at, livekit_room from call_sessions")
    assert row["status"] == "ended" and row["ended_at"] is not None
    assert row["livekit_room"] == "call-abc"
    assert (
        await client.get("/agent/v1/order", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401


async def test_ending_needs_a_session(client):
    assert (await client.post("/agent/v1/sessions/end")).status_code == 401
