"""Flags calls where the agent goes silent after the customer has finished speaking.

In live Gemini Live calls the agent sometimes did not answer for 35-90 s, with nothing in the
logs to say why. Our own VAD still sees when the customer stops, so this records that moment
and warns when neither thinking nor speaking follows, then reports how long recovery took.
The next occurrence leaves timings to diagnose instead of a guess.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("kothabot.watchdog")

SILENT_AFTER_SECONDS = 10.0


class ResponseWatchdog:
    def __init__(self, timeout: float = SILENT_AFTER_SECONDS) -> None:
        self.timeout = timeout
        self.agent_state = "initializing"
        self.waiting_since: float | None = None  # first customer stop not yet answered
        self.warned = False
        self.stalls: list[float] = []  # seconds each warned stall lasted, once it ended

    def on_user_state(self, event: Any) -> None:
        stopped = event.old_state == "speaking" and event.new_state != "speaking"
        # Speech over an agent that is already answering needs no new answer.
        if stopped and self.waiting_since is None and self.agent_state == "listening":
            self.waiting_since = event.created_at

    def on_agent_state(self, event: Any) -> None:
        self.agent_state = event.new_state
        if event.new_state in ("thinking", "speaking") and self.waiting_since is not None:
            if self.warned:
                waited = event.created_at - self.waiting_since
                self.stalls.append(waited)
                logger.warning("agent recovered %.1f s after the customer stopped", waited)
            self.waiting_since, self.warned = None, False

    def check(self, now: float) -> None:
        if self.waiting_since is None or self.warned:
            return
        if now - self.waiting_since >= self.timeout:
            self.warned = True
            logger.warning(
                "no agent response %.0f s after the customer stopped speaking (agent %s)",
                now - self.waiting_since,
                self.agent_state,
            )
