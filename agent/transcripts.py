"""Saves finished turns, in order, without ever blocking the live call.

LiveKit reports a turn when it completes; the HTTP post to the backend runs on a queue so a
slow database cannot add latency to the next reply. If a post fails the turn is dropped with a
log line: losing one transcript row must never end a call.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agent.tools import HttpToolExecutor
from agent.turn_metrics import agent_latency, customer_latency
from agent_core.brain import unwrap_untrusted

logger = logging.getLogger("kothabot.transcripts")


class TranscriptWriter:
    def __init__(self, backend: HttpToolExecutor) -> None:
        self.backend = backend
        self.queue: asyncio.Queue[tuple[str, str, dict[str, int]] | None] = asyncio.Queue()
        self._customer_metrics: dict[str, Any] | None = None
        self._task = asyncio.ensure_future(self._drain())

    def on_message(self, role: str, text: str, metrics: dict[str, Any] | None) -> None:
        """Called for every finished chat message; only customer and agent speech is stored."""
        # on_user_turn_completed wrapped the customer text for the LLM; store what they said.
        text = unwrap_untrusted(text or "").strip()
        if role not in ("user", "assistant") or not text:
            return
        if role == "user":
            self._customer_metrics = metrics
            self.queue.put_nowait(("customer", text, customer_latency(metrics)))
        else:
            latency = agent_latency(metrics, self._customer_metrics)
            self.queue.put_nowait(("agent", text, latency))

    async def _drain(self) -> None:
        while (item := await self.queue.get()) is not None:
            speaker, text, latency = item
            try:
                await self.backend.post_turn(speaker, text, latency)
            except Exception as exc:  # keep the call alive; see module docstring
                logger.warning("could not store a %s turn: %s", speaker, type(exc).__name__)

    async def close(self) -> None:
        """Flush what is queued, then stop."""
        self.queue.put_nowait(None)
        await self._task
