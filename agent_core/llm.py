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
    # "off" asks OpenRouter to skip the model's thinking step, which otherwise delays the first
    # token; empty keeps the model's default.
    reasoning: str = ""


def extra_body(config: LLMConfig) -> dict[str, Any]:
    """OpenRouter-specific request fields; shared by the chat client, the voice worker and the
    benchmark so all three send the same thing."""
    # Route to the lowest-latency provider for this model.
    extra: dict[str, Any] = {"provider": {"sort": "latency"}}
    if config.reasoning == "off":
        extra["reasoning"] = {"enabled": False}
    return extra


def request_kwargs(
    config: LLMConfig, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """The exact request every caller sends, so the benchmark measures what production runs."""
    return {
        "model": config.model,
        "messages": messages,
        "tools": tools or None,
        "stream": True,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "extra_body": extra_body(config),
    }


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
            **request_kwargs(self.config, messages, tools)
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
