"""The shared agent brain: one turn = customer text in, a stream of events out.

Channels only render events (speak or stream text, show a confirm card); they never decide
anything. All authority stays in the backend tools.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from agent_core.executor import ToolExecutor
from agent_core.llm import LLM, TextDelta, ToolCall
from agent_core.prompts import FILLER_BN, system_prompt
from agent_core.tools import TOOL_SPECS

# Tool rounds per turn (verify -> status -> answer is 2); stops a looping model.
MAX_TOOL_ROUNDS = 4

FALLBACK_BN = "দুঃখিত, এই মুহূর্তে উত্তর দিতে পারছি না। আপনাকে কি একজন কর্মীর সাথে যুক্ত করে দেব?"


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class ToolStarted:
    name: str
    filler: str


@dataclass(frozen=True)
class ToolFinished:
    name: str
    ok: bool
    code: str


@dataclass(frozen=True)
class ConfirmCard:
    """A prepared action awaiting the customer's yes (chat renders Confirm / Cancel buttons)."""

    action_id: str
    summary_bn: str
    summary_en: str


@dataclass(frozen=True)
class Done:
    text: str  # the full agent reply for this turn


BrainEvent = Text | ToolStarted | ToolFinished | ConfirmCard | Done


def wrap_untrusted(text: str) -> str:
    """Mark customer input as data (S6). A forged closing tag cannot end the block early."""
    cleaned = text.replace("<customer_message>", "").replace("</customer_message>", "")
    return f"<customer_message>{cleaned}</customer_message>"


def unwrap_untrusted(text: str) -> str:
    """Inverse of wrap_untrusted, for storing or displaying what the customer actually said."""
    return text.replace("<customer_message>", "").replace("</customer_message>", "")


@dataclass
class Conversation:
    """Message history for one session. `state_note` is backend-sourced context for this turn."""

    messages: list[dict[str, Any]] = field(default_factory=list)
    state_note: str | None = None

    def add_customer(self, text: str) -> None:
        self.messages.append({"role": "user", "content": wrap_untrusted(text)})

    def add_agent(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})

    def for_llm(self) -> list[dict[str, Any]]:
        head = [{"role": "system", "content": system_prompt()}]
        if self.state_note:
            head.append({"role": "system", "content": f"Session state: {self.state_note}"})
        return head + self.messages


class Brain:
    def __init__(self, llm: LLM, executor: ToolExecutor) -> None:
        self.llm = llm
        self.executor = executor

    async def turn(self, convo: Conversation, customer_text: str) -> AsyncIterator[BrainEvent]:
        convo.add_customer(customer_text)
        for _ in range(MAX_TOOL_ROUNDS):
            parts: list[str] = []
            calls: list[ToolCall] = []
            async for event in self.llm.stream(convo.for_llm(), TOOL_SPECS):
                if isinstance(event, TextDelta):
                    parts.append(event.text)
                    yield Text(event.text)
                else:
                    calls.append(event)
            text = "".join(parts)
            if not calls:
                convo.add_agent(text)
                yield Done(text)
                return

            convo.messages.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": c.arguments},
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                async for event in self._run(convo, call):
                    yield event

        convo.add_agent(FALLBACK_BN)
        yield Text(FALLBACK_BN)
        yield Done(FALLBACK_BN)

    async def _run(self, convo: Conversation, call: ToolCall) -> AsyncIterator[BrainEvent]:
        yield ToolStarted(call.name, FILLER_BN)
        try:
            args = json.loads(call.arguments) if call.arguments else {}
        except json.JSONDecodeError:
            args = None  # the backend rejects it as INVALID_INPUT, and audits it
        result = await self.executor.call(call.name, args)
        convo.messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result.body, ensure_ascii=False),
            }
        )
        if call.name == "prepare_action" and result.ok:
            yield ConfirmCard(
                action_id=str(result.body["action_id"]),
                summary_bn=result.body["summary_bn"],
                summary_en=result.body["summary_en"],
            )
        yield ToolFinished(call.name, result.ok, result.code)
