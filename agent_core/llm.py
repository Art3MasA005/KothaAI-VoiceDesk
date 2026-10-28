"""Streaming chat-completions client. OpenRouter speaks the OpenAI API, so one client covers
every model; base URL, key and model id come from the caller's config (CLAUDE.md rule 6)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

from openai import AsyncOpenAI


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON from the model; may be malformed


LLMEvent = TextDelta | ToolCall


class LLM(Protocol):
    def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]: ...


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.3
    max_tokens: int = 300


class OpenRouterLLM:
    def __init__(self, config: LLMConfig) -> None:
        if not (config.base_url and config.api_key and config.model):
            raise ValueError("LLM base_url, api_key and model must all be set")
        self.config = config
        self.client = AsyncOpenAI(base_url=config.base_url, api_key=config.api_key, timeout=30)

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:
        response = await self.client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            tools=tools or None,
            stream=True,
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
            # OpenRouter: route to the lowest-latency provider for this model.
            extra_body={"provider": {"sort": "latency"}},
        )
        calls: dict[int, dict[str, str]] = {}
        async for chunk in response:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield TextDelta(delta.content)
            for tc in delta.tool_calls or []:
                slot = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["arguments"] += tc.function.arguments
        for index in sorted(calls):
            slot = calls[index]
            yield ToolCall(
                id=slot["id"] or f"call_{index}", name=slot["name"], arguments=slot["arguments"]
            )
