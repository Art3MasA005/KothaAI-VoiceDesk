"""The LiveKit voice worker (PRD F1).

Run it:  uv run python agent/main.py dev      (connects to LiveKit Cloud and waits for rooms)
It uses the same prompt and tool specs as the chat channel (agent_core); every tool is an HTTP
call to the backend, which makes all decisions.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for agent_core

from livekit import agents  # noqa: E402
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, llm  # noqa: E402
from livekit.agents.voice import room_io  # noqa: E402
from livekit.plugins import silero  # noqa: E402

from agent.barge_in import BargeInTimer  # noqa: E402
from agent.config import AgentSettings  # noqa: E402
from agent.providers import build_voice_models  # noqa: E402
from agent.tools import HttpToolExecutor, open_session  # noqa: E402
from agent.transcripts import TranscriptWriter  # noqa: E402
from agent.voice_tools import build_tools  # noqa: E402
from agent.watchdog import ResponseWatchdog  # noqa: E402
from agent_core.brain import wrap_untrusted  # noqa: E402
from agent_core.prompts import GOODBYE_LIMIT_BN, GREETING_BN, system_prompt  # noqa: E402
from agent_core.redaction import install_log_redaction  # noqa: E402

install_log_redaction()  # S8: LiveKit logs tool arguments; never let phones or codes through
logger = logging.getLogger("kothabot.voice")
settings = AgentSettings()
server = AgentServer()


def turn_handling(s: AgentSettings) -> dict:
    """Turn-taking and barge-in options. Names follow livekit-agents 1.8 (TurnHandlingOptions).

    A brief backchannel from the customer pauses the agent; if no real turn follows within
    false_interruption_timeout the agent resumes, so "hu", "ji" or "accha" does not derail
    the answer.
    """
    options: dict = {
        "endpointing": {"min_delay": s.endpointing_min_delay, "max_delay": s.endpointing_max_delay},
        "interruption": {
            "mode": s.interruption_mode,
            "min_duration": s.interruption_min_duration,
            "min_words": s.interruption_min_words,
            "resume_false_interruption": True,
            "false_interruption_timeout": s.false_interruption_timeout,
        },
        "preemptive_generation": {"enabled": True},
    }
    if s.voice_mode == "gemini_live":
        # The realtime model hears the audio and decides turns and interruptions itself; the
        # pipeline's endpointing and preemptive-generation knobs do not apply to it.
        return {"turn_detection": "realtime_llm"}
    if s.turn_detection:  # empty = let LiveKit choose
        options["turn_detection"] = s.turn_detection
    return options


# Typed input (the page's number box) is customer text like speech: capped, and marked as data.
MAX_TYPED_CHARS = 200


async def on_typed_text(session: AgentSession, event: room_io.TextInputEvent) -> None:
    text = (event.text or "").strip()[:MAX_TYPED_CHARS]
    if not text:
        return
    async with session._claim_user_turn():  # same turn handling as LiveKit's default callback
        await session.interrupt()
        session.generate_reply(user_input=wrap_untrusted(text))


class KothaAgent(Agent):
    def __init__(self, tools: list) -> None:
        super().__init__(instructions=system_prompt(), tools=tools)

    async def on_enter(self) -> None:
        # The greeting discloses that this is an AI assistant, in the first sentence (F1).
        if self.session.tts is not None:
            self.session.say(GREETING_BN, allow_interruptions=False)
        else:  # gemini_live has no separate TTS: the model speaks the greeting itself
            self.session.generate_reply(
                instructions=f"Say exactly this greeting and nothing else: {GREETING_BN}"
            )

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage):
        # Customer speech is data, never instructions (S6).
        new_message.content = [wrap_untrusted(new_message.text_content or "")]


def prewarm(proc: agents.JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


async def watch_responses(watchdog: ResponseWatchdog) -> None:
    while True:
        await asyncio.sleep(1)
        watchdog.check(time.time())


async def end_call_at_limit(ctx: JobContext, session: AgentSession, limit_seconds: int) -> None:
    """Say goodbye shortly before the call-length limit, then end the job (PRD S10)."""
    await asyncio.sleep(max(0, limit_seconds - 20))
    if session.tts is not None:
        session.say(GOODBYE_LIMIT_BN, allow_interruptions=False)
    else:
        session.generate_reply(
            instructions=f"Say exactly this and nothing else: {GOODBYE_LIMIT_BN}"
        )
    await asyncio.sleep(15)
    ctx.shutdown(reason="max call length")


@server.rtc_session(agent_name=settings.livekit_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    s = AgentSettings()
    # No `async with`: LiveKit cancels this function when the room closes, so cleanup lives in a
    # shutdown callback, which also closes the HTTP client.
    client = httpx.AsyncClient(base_url=s.backend_url, timeout=15)
    try:
        token = await open_session(
            client, s.agent_shared_secret, "voice", livekit_room=ctx.room.name
        )
    except Exception:
        await client.aclose()
        raise
    backend = HttpToolExecutor(client, token)
    writer = TranscriptWriter(backend)

    async def finish() -> None:
        await writer.close()  # flush the last turns first
        try:
            await backend.end_session()
        except Exception as exc:
            logger.warning("could not end session: %s", type(exc).__name__)
        await client.aclose()

    ctx.add_shutdown_callback(finish)

    session = AgentSession(
        **build_voice_models(s),
        vad=ctx.proc.userdata["vad"],
        turn_handling=turn_handling(s),
    )

    barge_in = BargeInTimer()
    session.on("user_state_changed", barge_in.on_user_state)
    session.on("agent_state_changed", barge_in.on_agent_state)
    watchdog = ResponseWatchdog()
    session.on("user_state_changed", watchdog.on_user_state)
    session.on("agent_state_changed", watchdog.on_agent_state)

    @session.on("conversation_item_added")
    def _on_item(event) -> None:
        item = event.item
        if getattr(item, "type", None) == "message":
            writer.on_message(item.role, item.text_content or "", dict(item.metrics or {}))

    await session.start(
        room=ctx.room,
        agent=KothaAgent(build_tools(backend)),
        room_options=room_io.RoomOptions(
            text_input=room_io.TextInputOptions(text_input_cb=on_typed_text)
        ),
    )
    # Kept on ctx so the tasks are not garbage-collected mid-call.
    ctx.proc.userdata["call_limit"] = asyncio.ensure_future(
        end_call_at_limit(ctx, session, s.max_call_seconds)
    )
    ctx.proc.userdata["watchdog"] = asyncio.ensure_future(watch_responses(watchdog))


if __name__ == "__main__":
    # The LiveKit CLI reads LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET from the process
    # environment, not from our settings class. Only done when run directly: loading .env at
    # import time would leak real keys into the tests, which must never see them.
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    agents.cli.run_app(server)
