"""The shared agent brain: one turn = customer text in, a stream of events out.

Channels only render events (speak or stream text, show a confirm card); they never decide
anything. All authority stays in the backend tools.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from agent_core.executor import ToolExecutor
from agent_core.llm import LLM, TextDelta, ToolCall
from agent_core.prompts import FILLER_BN, GREETING_BN, GREETING_EN, system_prompt
from agent_core.tools import TOOL_SPECS

# Tool rounds per turn (verify -> status -> answer is 2); stops a looping model.
MAX_TOOL_ROUNDS = 4

FALLBACK_BN = "দুঃখিত, এই মুহূর্তে উত্তর দিতে পারছি না। আপনাকে কি একজন কর্মীর সাথে যুক্ত করে দেব?"

# The fixed opening line is the app's, not the model's. Left in history, the Bangla salaam
# pulled English conversations into Bangla and made the model answer its own salaam
# (scenario suite, 2026-11-08); the web chat may also have shown the English one instead.
GREETINGS = frozenset({GREETING_BN, GREETING_EN})
GREETED_NOTE = (
    "The app has already greeted the customer. Do not greet again, and answer a salaam only "
    "if the customer says one."
)
# Sent last, after tool results. Tool results and KB passages are mostly Bangla, and the model
# answered English questions in Bangla even with the system-prompt rule. Replaying one FQ05
# turn 3 times each (2026-11-08): no reminder 0/3 English, a generic one naming "Bangla
# script" 0/3, this script-aware one 3/3. Bengali script is detected in code; Latin letters
# may be English or Banglish, so the model decides between those two.
REMINDER_BANGLA = "The customer's latest message is in Bangla: reply in Bangla script."
REMINDER_LATIN = (
    "The customer's latest message is written in Latin letters. If it is English, reply only "
    "in English, translating any Bangla facts above. If it is Banglish (Bangla words in Latin "
    "letters), reply in Bangla script."
)
_BENGALI = re.compile("[ঀ-৿]")


def language_reminder(customer_text: str) -> str:
    return REMINDER_BANGLA if _BENGALI.search(customer_text) else REMINDER_LATIN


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
        history = [m for m in self.messages if not _is_greeting(m)]
        if len(history) < len(self.messages):
            head.append({"role": "system", "content": GREETED_NOTE})
        latest = next((m for m in reversed(history) if m["role"] == "user"), None)
        if latest is None:
            return head + history
        reminder = language_reminder(unwrap_untrusted(latest["content"]))
        return head + history + [{"role": "system", "content": reminder}]


def _is_greeting(message: dict[str, Any]) -> bool:
    return message["role"] == "assistant" and message.get("content") in GREETINGS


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
