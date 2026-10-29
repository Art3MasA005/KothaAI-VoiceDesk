"""The structured outcome of a finished conversation (PRD F5, table call_outcomes)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal[
    "order_status",
    "cancel_order",
    "confirm_order",
    "address_change",
    "refund_request",
    "policy_question",
    "human_handoff",
    "other",
    "no_conversation",
]
Language = Literal["bn", "en", "banglish"]


class Outcome(BaseModel):
    """What the model writes; anything else it adds is ignored, anything missing is rejected."""

    summary: str = Field(min_length=1, max_length=600)
    intent: Intent
    resolved: bool
    follow_up_needed: bool
    language: Language


class ActionTaken(BaseModel):
    """One thing the agent did, taken from the audit log, never from the model's own account."""

    tool: str
    detail: str | None = None
