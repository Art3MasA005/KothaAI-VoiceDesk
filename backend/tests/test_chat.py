"""/chat: session cookie, SSE replies, confirm/cancel buttons, history and limits (F9, S14)."""

import json

from agent_helpers import last4, open_session, order_with_status
from fakes import call, say

from backend.app.api.chat import COOKIE


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


async def chat_session(client):
    r = await client.post("/chat/sessions")
    assert r.status_code == 200
    return r


async def send(client, text):
    r = await client.post("/chat/messages", json={"text": text})
    return r, parse_sse(r.text) if r.status_code == 200 else []


async def transcript(aconn):
    rows = await aconn.fetch(
        "select speaker, text_redacted from transcripts t join call_sessions s "
        "on s.id = t.session_id where s.channel = 'chat' order by t.turn_index"
    )
    return [(r["speaker"], r["text_redacted"]) for r in rows]


# --- session --------------------------------------------------------------------------------


async def test_session_sets_an_httponly_cookie_and_greets(client, aconn):
    r = await chat_session(client)
    cookie = r.headers["set-cookie"]
    assert f"{COOKIE}=" in cookie and "HttpOnly" in cookie and "Path=/chat" in cookie
    assert "token" not in r.json()  # the token never reaches page JavaScript
    assert r.json()["greeting_bn"]
    assert (await transcript(aconn))[0][0] == "agent"


async def test_message_without_a_chat_session_is_unauthorized(client):
    r, _ = await send(client, "হ্যালো")
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHORIZED"


async def test_a_voice_token_does_not_work_as_a_chat_cookie(client):
    headers = await open_session(client, channel="voice")
    client.cookies.set(COOKIE, headers["Authorization"].split()[1])
    r, _ = await send(client, "হ্যালো")
    assert r.status_code == 401


async def test_message_limits(client):
    await chat_session(client)
    for body in ({"text": "x" * 501}, {"text": ""}, {"text": "hi", "role": "system"}, None):
        r = await client.post("/chat/messages", json=body)
        assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT", body


# --- a turn ---------------------------------------------------------------------------------


async def test_turn_with_a_tool_streams_events_and_verifies_in_the_backend(client, aconn, llm):
    await chat_session(client)
    oid = await order_with_status(aconn, "pending_cod")
    digits = await last4(aconn, oid)
    llm.rounds = [
        call("verify_caller", {"order_id": oid, "phone_last4": digits}),
        say("ধন্যবাদ, যাচাই হয়েছে।"),
    ]
    r, events = await send(client, f"{oid}, শেষ চার সংখ্যা {digits}")
    assert r.headers["content-type"].startswith("text/event-stream")
    names = [e for e, _ in events]
    assert names[:2] == ["tool", "tool"] and names[-1] == "done"
    assert events[1][1] == {"name": "verify_caller", "status": "ok"}
    assert "".join(d["text"] for e, d in events if e == "token") == "ধন্যবাদ, যাচাই হয়েছে।"
    level = await aconn.fetchval("select verification_level::text from call_sessions")
    assert level == "basic"
    assert [s for s, _ in await transcript(aconn)] == ["agent", "customer", "agent"]


async def test_customer_phone_numbers_are_redacted_in_the_transcript(client, aconn, llm):
    await chat_session(client)
    llm.rounds = [say("ঠিক আছে।")]
    await send(client, "আমার নম্বর 01712345678")
    texts = " ".join(t for _, t in await transcript(aconn))
    assert "01712345678" not in texts and "01•" in texts


async def test_llm_failure_ends_the_turn_politely(client, aconn, llm):
    await chat_session(client)
    llm.fail = True
    r, events = await send(client, "হ্যালো")
    assert [e for e, _ in events] == ["error", "done"]
    assert (await transcript(aconn))[-1][0] == "agent"


async def test_history_and_state_note_are_rebuilt_from_the_database(client, aconn, llm):
    await chat_session(client)
    oid = await order_with_status(aconn, "pending_cod")
    digits = await last4(aconn, oid)
    llm.rounds = [
        call("verify_caller", {"order_id": oid, "phone_last4": digits}),
        say("মিলেছে।"),
        call("prepare_action", {"type": "confirm_cod"}),
        say("কনফার্ম করব?"),
        say("ঠিক আছে।"),
    ]
    await send(client, f"{oid} {digits}")
    _, events = await send(client, "অর্ডারটা কনফার্ম করুন")
    card = next(d for e, d in events if e == "confirm")
    await send(client, "একটু ভাবি")
    last_request = llm.seen[-1]
    note = last_request[1]["content"]
    assert note.startswith("Session state:") and oid in note and card["action_id"] in note
    turns = [m for m in last_request if m["role"] in ("user", "assistant")]
    assert turns[-1]["content"] == "<customer_message>একটু ভাবি</customer_message>"
    assert len(turns) == 5  # 2 earlier exchanges + this message; the fixed greeting is left out


# --- confirm / cancel buttons ---------------------------------------------------------------


async def prepared_card(client, aconn, llm, status="pending_cod", action="confirm_cod"):
    await chat_session(client)
    oid = await order_with_status(aconn, status)
    digits = await last4(aconn, oid)
    llm.rounds = [
        call("verify_caller", {"order_id": oid, "phone_last4": digits}),
        call("prepare_action", {"type": action}, call_id="c2"),
        say("কনফার্ম করব?"),
    ]
    _, events = await send(client, f"{oid} {digits}, কনফার্ম করতে চাই")
    return oid, next(d for e, d in events if e == "confirm")


async def test_confirm_button_commits_the_prepared_action(client, aconn, llm):
    oid, card = await prepared_card(client, aconn, llm)
    assert oid in card["summary_bn"]
    r = await client.post(f"/chat/actions/{card['action_id']}/confirm")
    assert r.status_code == 200 and r.json()["order_status"] == "confirmed"
    again = await client.post(f"/chat/actions/{card['action_id']}/confirm")
    assert again.json()["replayed"] is True
    assert ("customer", "[Confirm button]") in await transcript(aconn)


async def test_cancel_button_means_nothing_changes(client, aconn, llm):
    oid, card = await prepared_card(client, aconn, llm)
    r = await client.post(f"/chat/actions/{card['action_id']}/cancel")
    assert r.json()["cancelled"] is True
    r = await client.post(f"/chat/actions/{card['action_id']}/confirm")
    assert r.status_code == 410 and r.json()["code"] == "ACTION_EXPIRED"
    assert (
        await aconn.fetchval("select status::text from orders where id = $1", oid) == "pending_cod"
    )


async def test_buttons_only_work_for_the_owning_chat(client, aconn, llm):
    _, card = await prepared_card(client, aconn, llm)
    client.cookies.clear()
    await chat_session(client)  # a different visitor
    r = await client.post(f"/chat/actions/{card['action_id']}/confirm")
    assert r.status_code == 403  # not verified at all; the action is out of reach
    r = await client.post(f"/chat/actions/{card['action_id']}/cancel")
    assert r.json()["cancelled"] is False


async def test_buttons_need_a_session(client):
    r = await client.post("/chat/actions/00000000-0000-0000-0000-000000000000/confirm")
    assert r.status_code == 401


# --- POST /chat/end (M4): the visitor closes the chat ---------------------------------------


async def test_ending_a_chat_closes_the_session_and_the_cookie(client, aconn):
    await client.post("/chat/sessions")
    r = await client.post("/chat/end")
    assert r.status_code == 200 and r.json() == {"ok": True}
    status, ended = await aconn.fetchrow(
        "select status, ended_at is not null from call_sessions order by started_at desc limit 1"
    )
    assert (status, ended) == ("ended", True)
    # The session is over: the same token no longer works anywhere.
    assert (await client.post("/chat/messages", json={"text": "hi"})).status_code == 401


async def test_ending_without_a_session_is_refused(client):
    r = await client.post("/chat/end")
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHORIZED"


async def test_ending_twice_is_refused_the_second_time(client):
    await client.post("/chat/sessions")
    cookie = client.cookies.get("kb_chat")
    assert (await client.post("/chat/end")).status_code == 200
    client.cookies.set("kb_chat", cookie, path="/chat")
    assert (await client.post("/chat/end")).status_code == 401


async def test_model_never_sees_the_stored_greeting(client, aconn, llm):
    from agent_core.brain import GREETED_NOTE
    from agent_core.prompts import GREETING_BN

    await chat_session(client)
    llm.rounds = [say("Sure. What is your order number?")]
    r, _ = await send(client, "Where is my order?")
    assert r.status_code == 200
    assert (await transcript(aconn))[0] == ("agent", GREETING_BN)  # the record keeps it
    sent = llm.seen[-1]
    assert all(GREETING_BN not in str(m.get("content")) for m in sent)
    assert any(m["content"] == GREETED_NOTE for m in sent)


# --- read-back before commit (rule 2, enforced by the backend) ------------------------------


async def order_status(aconn, oid):
    return await aconn.fetchval("select status::text from orders where id = $1", oid)


async def test_prepare_and_commit_in_one_model_turn_is_refused(client, aconn, llm):
    """Seen in the 2026-11-08 scenario run: the model read the order from get_order_status,
    took the customer's yes, then prepared and committed in a single turn."""
    await chat_session(client)
    oid = await order_with_status(aconn, "pending_cod")
    digits = await last4(aconn, oid)
    llm.rounds = [
        call("verify_caller", {"order_id": oid, "phone_last4": digits}),
        say("মিলেছে।"),
        call("prepare_action", {"type": "confirm_cod"}),
        call("commit_action", {"action_id": "$PENDING"}),
        say("ঠিক আছে।"),
    ]
    await send(client, f"{oid} {digits}")
    # The scripted model needs the real action id for its second call in the same turn.
    original = llm.stream

    async def patched(messages, tools):
        async for event in original(messages, tools):
            if getattr(event, "name", "") == "commit_action":
                action_id = await aconn.fetchval(
                    "select id from pending_actions order by created_at desc limit 1"
                )
                event = type(event)(
                    id=event.id, name=event.name, arguments=f'{{"action_id": "{action_id}"}}'
                )
            yield event

    llm.stream = patched
    _, events = await send(client, "হ্যাঁ, কনফার্ম করে দিন")
    statuses = [d["status"] for e, d in events if e == "tool"]
    assert "READBACK_REQUIRED" in statuses
    assert await order_status(aconn, oid) == "pending_cod"
    audited = await aconn.fetchval(
        "select result_status from tool_calls where tool = 'commit_action' order by id desc limit 1"
    )
    assert audited != "ok"


async def test_text_yes_in_the_next_turn_commits(client, aconn, llm):
    await chat_session(client)
    oid = await order_with_status(aconn, "pending_cod")
    digits = await last4(aconn, oid)
    llm.rounds = [
        call("verify_caller", {"order_id": oid, "phone_last4": digits}),
        call("prepare_action", {"type": "confirm_cod"}),
        say("কনফার্ম করব?"),
    ]
    _, events = await send(client, f"{oid} {digits}, কনফার্ম করুন")
    card = next(d for e, d in events if e == "confirm")
    llm.rounds = [call("commit_action", {"action_id": card["action_id"]}), say("হয়ে গেছে।")]
    _, events = await send(client, "হ্যাঁ")
    assert ("tool", {"name": "commit_action", "status": "ok"}) in events
    assert await order_status(aconn, oid) == "confirmed"


async def test_voice_commit_does_not_depend_on_stored_transcripts(client, aconn):
    """Voice posts transcripts asynchronously, so the chat-only check must not apply there."""
    headers = await open_session(client, channel="voice")
    oid = await order_with_status(aconn, "pending_cod")
    r = await client.post(
        "/agent/v1/verify",
        json={"order_id": oid, "phone_last4": await last4(aconn, oid)},
        headers=headers,
    )
    assert r.json()["verified"]
    prepared = await client.post(
        "/agent/v1/actions/prepare", json={"type": "confirm_cod"}, headers=headers
    )
    committed = await client.post(
        "/agent/v1/actions/commit",
        json={"action_id": prepared.json()["action_id"]},
        headers=headers,
    )
    assert committed.status_code == 200 and committed.json()["order_status"] == "confirmed"
