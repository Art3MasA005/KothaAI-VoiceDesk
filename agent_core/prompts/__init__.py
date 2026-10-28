"""Versioned prompts shared by the voice and chat channels (CLAUDE.md rule 13)."""

from __future__ import annotations

from functools import cache
from pathlib import Path

PROMPT_VERSION = "2026-10-29.3"

GREETING_BN = "আসসালামু আলাইকুম, আমি দেশি বাজারের এআই সহকারী। কীভাবে সাহায্য করতে পারি?"
GREETING_EN = "Hello, I'm Deshi Bazar's AI assistant. How can I help you?"

# Said while a tool runs, so the line is never silent (PRD Section 11).
FILLER_BN = "একটু দেখছি…"


@cache
def system_prompt() -> str:
    return (Path(__file__).parent / "system.md").read_text(encoding="utf-8").strip()
