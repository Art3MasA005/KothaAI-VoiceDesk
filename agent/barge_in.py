"""Measures barge-in from inside the worker (PRD F1: the agent stops within 300 ms).

When the customer starts speaking while the agent is talking, this records how long the agent
takes to leave its "speaking" state. It is the framework-side reaction time, so it excludes the
network delay to the browser (a few tens of milliseconds) but is exact about our own settings
(VAD, min interruption duration). Measuring from the audio the client receives is unreliable:
the natural pause between two sentences looks just like a stop.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("kothabot.bargein")

# Longer than this and the agent stopping is not a reaction to that speech (it finished).
MAX_REACTION_SECONDS = 3.0


class BargeInTimer:
    def __init__(self) -> None:
        self.user_started: float | None = None
        self.agent_speaking = False
        self.samples_ms: list[int] = []

    def on_user_state(self, event: Any) -> None:
        if event.new_state == "speaking" and event.old_state != "speaking":
            # Only a start that overlaps the agent's speech can be a barge-in.
            self.user_started = event.created_at if self.agent_speaking else None

    def on_agent_state(self, event: Any) -> None:
        if event.new_state == "speaking":
            self.agent_speaking = True
            return
        was_speaking, self.agent_speaking = event.old_state == "speaking", False
        started = self.user_started
        if not (was_speaking and started is not None):
            return
        elapsed = event.created_at - started
        self.user_started = None
        if 0 <= elapsed <= MAX_REACTION_SECONDS:
            ms = round(elapsed * 1000)
            self.samples_ms.append(ms)
            logger.info("barge-in: agent stopped %d ms after the customer started speaking", ms)
