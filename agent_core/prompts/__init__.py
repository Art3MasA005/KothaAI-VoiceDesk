"""Versioned prompts shared by the voice and chat channels (CLAUDE.md rule 13)."""

from __future__ import annotations

from functools import cache
from pathlib import Path

PROMPT_VERSION = "2026-10-30.7"

GREETING_BN = "আসসালামু আলাইকুম, আমি দেশি বাজারের এআই সহকারী। কীভাবে সাহায্য করতে পারি?"
GREETING_EN = "Hello, I'm Deshi Bazar's AI assistant. How can I help you?"

# Said just before the 8-minute call limit (PRD S10) ends the call.
GOODBYE_LIMIT_BN = (
    "দুঃখিত, এই কলের সময়সীমা শেষ হয়ে এসেছে। আরও সাহায্য লাগলে আবার কল করুন বা চ্যাটে লিখুন। ধন্যবাদ!"
)

# Said while a tool runs, so the line is never silent (PRD Section 11).
FILLER_BN = "একটু দেখছি…"


@cache
def system_prompt() -> str:
    return (Path(__file__).parent / "system.md").read_text(encoding="utf-8").strip()


@cache
def summary_prompt() -> str:
    """Instructions for the after-call summary and outcome (F5)."""
    return (Path(__file__).parent / "summary.md").read_text(encoding="utf-8").strip()
