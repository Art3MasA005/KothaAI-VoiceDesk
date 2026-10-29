"""Admin panel API schemas (PRD F6, F8, S11, S13)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from backend.app.models.agent import StrictModel


class StaffUser(BaseModel):
    """A signed-in panel user. The role comes from Supabase app_metadata, which only the service
    role can write, so a user cannot promote themselves."""

    id: UUID
    role: Literal["admin", "viewer"]


class ApprovalDecisionRequest(StrictModel):
    decision: Literal["approve", "reject"]


class ApprovalDecided(BaseModel):
    request_id: UUID
    order_id: str
    status: Literal["approved", "rejected"]
    decided_at: datetime
