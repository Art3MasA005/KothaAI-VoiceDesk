"""Schemas for the voice entry points (token endpoint and the worker's transcript posts)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from backend.app.models.agent import StrictModel

# A latency above this is a measurement glitch, not a real call; reject instead of storing it.
MAX_MS = 600_000


class TurnLatency(StrictModel):
    stt_ms: int | None = Field(default=None, ge=0, le=MAX_MS)
    llm_ttft_ms: int | None = Field(default=None, ge=0, le=MAX_MS)
    tts_ttfb_ms: int | None = Field(default=None, ge=0, le=MAX_MS)
    eou_ms: int | None = Field(default=None, ge=0, le=MAX_MS)
    v2v_ms: int | None = Field(default=None, ge=0, le=MAX_MS)


class TranscriptTurn(StrictModel):
    speaker: Literal["customer", "agent"]
    text: str = Field(min_length=1, max_length=2000)
    latency: TurnLatency = Field(default_factory=TurnLatency)


class VoiceToken(BaseModel):
    url: str
    token: str
    room: str
