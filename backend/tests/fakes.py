"""A scripted LLM, so brain and chat tests run without network or cost."""

from __future__ import annotations

import copy
import json
from typing import Any

from agent_core.llm import TextDelta, ToolCall


def say(text: str) -> list:
    """One LLM round that streams `text` in two chunks."""
    mid = len(text) // 2
    return [TextDelta(text[:mid]), TextDelta(text[mid:])]


def call(name: str, args: Any, call_id: str = "c1") -> list:
    raw = args if isinstance(args, str) else json.dumps(args)
    return [ToolCall(id=call_id, name=name, arguments=raw)]


class ScriptedLLM:
    def __init__(self, *rounds: list) -> None:
        self.rounds = list(rounds)
        self.seen: list[list[dict[str, Any]]] = []
        self.fail = False

    async def stream(self, messages, tools):
        self.seen.append(copy.deepcopy(messages))
        if self.fail:
            raise RuntimeError("LLM down")
        for event in self.rounds.pop(0) if self.rounds else say("ঠিক আছে।"):
            yield event
