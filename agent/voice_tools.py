"""The agent_core tool specs, exposed to LiveKit as raw function tools.

Each tool just forwards to the backend over HTTP; arguments are not interpreted here, so the
model's JSON reaches the backend's validation untouched. While a slow tool runs, the agent says
a short filler line instead of going silent (PRD Section 11).
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from livekit.agents import RunContext, function_tool

from agent.tools import HttpToolExecutor
from agent_core.prompts import FILLER_BN
from agent_core.tools import TOOL_SPECS

# A tool that answers faster than this needs no filler; speaking over a 200 ms wait sounds odd.
FILLER_AFTER_SECONDS = 0.35


async def run_with_filler(
    context: RunContext, call: Any, *, delay: float = FILLER_AFTER_SECONDS
) -> Any:
    task = asyncio.ensure_future(call)
    done, _ = await asyncio.wait({task}, timeout=delay)
    # A realtime model (VOICE_MODE=gemini_live) speaks for itself and has no TTS to say a
    # filler with; calling say() there raises and would turn a good tool result into an error.
    if not done and getattr(context.session, "tts", None) is not None:
        # Not added to the chat history: it is a stall, not something the agent "decided" to say.
        context.session.say(FILLER_BN, allow_interruptions=True, add_to_chat_ctx=False)
    return await task


def build_tools(executor: HttpToolExecutor) -> list:
    tools = []
    for spec in TOOL_SPECS:
        fn = spec["function"]

        def make(name: str):
            async def handler(raw_arguments: dict[str, Any], context: RunContext) -> str:
                result = await run_with_filler(context, executor.call(name, raw_arguments))
                return json.dumps(result.body, ensure_ascii=False)

            return handler

        tools.append(
            function_tool(
                make(fn["name"]),
                raw_schema={
                    "name": fn["name"],
                    "description": fn["description"],
                    "parameters": fn["parameters"],
                },
            )
        )
    return tools
