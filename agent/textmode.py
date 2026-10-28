"""Talk to the agent in the terminal, without audio. Same brain and HTTP tools as the voice
worker, so this exercises the voice path minus speech.

Needs the backend running:  uv run uvicorn backend.app.main:app
Then:                       uv run python agent/textmode.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for agent_core

from agent.config import AgentSettings  # noqa: E402
from agent.tools import HttpToolExecutor, open_session  # noqa: E402
from agent_core.brain import (  # noqa: E402
    Brain,
    ConfirmCard,
    Conversation,
    Text,
    ToolFinished,
    ToolStarted,
)
from agent_core.llm import OpenRouterLLM  # noqa: E402
from agent_core.prompts import GREETING_BN  # noqa: E402

DIM, RESET = "\033[2m", "\033[0m"


async def main() -> int:
    settings = AgentSettings()
    if not settings.backend_url or not settings.agent_shared_secret:
        print("Set BACKEND_URL and AGENT_SHARED_SECRET in .env", file=sys.stderr)
        return 1
    llm = OpenRouterLLM(settings.llm_config())
    async with httpx.AsyncClient(base_url=settings.backend_url, timeout=15) as client:
        token = await open_session(client, settings.agent_shared_secret, channel="voice")
        brain = Brain(llm, HttpToolExecutor(client, token))
        convo = Conversation()
        convo.add_agent(GREETING_BN)
        print(f"agent: {GREETING_BN}\n{DIM}(empty line or Ctrl+C to quit){RESET}")
        while True:
            try:
                # input() blocks; run it off the event loop.
                text = (await asyncio.to_thread(input, "\nyou: ")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                break
            print("agent: ", end="", flush=True)
            async for event in brain.turn(convo, text):
                if isinstance(event, Text):
                    print(event.text, end="", flush=True)
                elif isinstance(event, ToolStarted):
                    print(f"{DIM}[{event.name}…]{RESET} ", end="", flush=True)
                elif isinstance(event, ToolFinished):
                    print(f"{DIM}[{event.name}: {event.code}]{RESET} ", end="", flush=True)
                elif isinstance(event, ConfirmCard):
                    print(f"{DIM}[awaiting yes: {event.summary_bn}]{RESET} ", end="", flush=True)
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
