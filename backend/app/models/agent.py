"""Request and response schemas for the agent tools (PRD Section 9).

Requests forbid unknown fields: in particular no tool accepts an order id after verification,
so an LLM cannot point a tool at another customer's order (S7).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def ascii_digits(value: str) -> str:
    """STT and LLMs often hand over Bangla numerals; the database stores ASCII digits."""
    return value.translate(_BN_DIGITS)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class VerifyRequest(StrictModel):
    order_id: str
    phone_last4: str

    @field_validator("order_id", mode="before")
    @classmethod
    def _normalize_order_id(cls, v: Any) -> str:
        # "DB-10234", "db 10234", "১০২৩৪" and "10234" all mean DB-10234.
        digits = re.sub(r"\D", "", ascii_digits(str(v)))
        if len(digits) != 5:
            raise ValueError("order id must have 5 digits")
        return f"DB-{digits}"

    @field_validator("phone_last4", mode="before")
    @classmethod
    def _normalize_last4(cls, v: Any) -> str:
        digits = re.sub(r"[\s-]", "", ascii_digits(str(v)))
        if not re.fullmatch(r"\d{4}", digits):
            raise ValueError("phone_last4 must be exactly 4 digits")
        return digits


class EmptyRequest(StrictModel):
    pass


class PrepareRequest(StrictModel):
    type: str = Field(min_length=1, max_length=40)
    params: dict[str, Any] = Field(default_factory=dict)


class ReasonParams(StrictModel):
    reason: str | None = Field(default=None, max_length=200)


class AddressParams(StrictModel):
    address: str = Field(min_length=10, max_length=300)


class CommitRequest(StrictModel):
    action_id: UUID


class ItemQuantityParams(StrictModel):
    product_id: int = Field(gt=0, strict=True)
    qty: int = Field(ge=0, le=10, strict=True)


class HandoffRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=300)


class OtpVerifyRequest(StrictModel):
    code: str

    @field_validator("code", mode="before")
    @classmethod
    def _normalize_code(cls, v: Any) -> str:
        digits = re.sub(r"[\s-]", "", ascii_digits(str(v)))
        if not re.fullmatch(r"\d{6}", digits):
            raise ValueError("code must be exactly 6 digits")
        return digits


class ApprovalRequest(StrictModel):
    type: Literal["refund", "partial_refund", "discount"]
    amount_bdt: int | None = Field(default=None, ge=1, le=1_000_000)
    reason: str = Field(min_length=1, max_length=300)


class KbSearchRequest(StrictModel):
    query: str = Field(min_length=1, max_length=300)


class ProductSearchRequest(StrictModel):
    """Both optional: no query and no category lists the categories and a few products."""

    query: str | None = Field(default=None, max_length=100)
    category: Literal["clothing", "electronics", "grocery"] | None = None


class CreateSessionRequest(StrictModel):
    channel: Literal["voice", "chat"] = "voice"
    direction: Literal["inbound", "outbound"] = "inbound"
    livekit_room: str | None = Field(default=None, max_length=200)


class SessionCreated(BaseModel):
    session_id: UUID
    token: str


class VerifyResult(BaseModel):
    verified: bool
    attempts_left: int
    locked: bool = False


class OrderItem(BaseModel):
    product_id: int
    name_bn: str
    name_en: str
    qty: int


class OrderStatus(BaseModel):
    order_id: str
    status: str
    payment_method: str
    payment_status: str
    total_bdt: int
    items: list[OrderItem]
    courier_status: str | None
    address: str


class PreparedAction(BaseModel):
    action_id: UUID
    action_type: str
    summary_bn: str
    summary_en: str
    expires_at: datetime


class CommitResult(BaseModel):
    action_id: UUID
    action_type: str
    order_id: str
    order_status: str
    replayed: bool = False


class OtpRequested(BaseModel):
    sent: bool
    masked_email: str
    expires_in_seconds: int


class OtpVerifyResult(BaseModel):
    verified: bool
    attempts_left: int


class ApprovalSubmitted(BaseModel):
    request_id: UUID
    status: Literal["pending"]
    already_pending: bool = False


class KbPassage(BaseModel):
    doc_id: str
    title: str
    score: float
    text: str


class KbResult(BaseModel):
    confident: bool
    note: str
    passages: list[KbPassage]
    doc_ids: list[str]


class ProductInfo(BaseModel):
    product_id: int
    name_bn: str
    name_en: str
    category: str
    price_bdt: int  # after any active discount
    base_price_bdt: int
    discount_percent: int
    free_delivery: bool
    in_stock: bool


class ProductSearchResult(BaseModel):
    products: list[ProductInfo]
    total_matches: int
    categories: list[str]
    note: str


class OfferInfo(BaseModel):
    type: str  # discount | free_delivery
    percent: int | None
    all_products: bool
    products: list[str]  # "English name / বাংলা নাম"
    ends_at: datetime | None


class OffersResult(BaseModel):
    offers: list[OfferInfo]
    offer_count: int
    note: str


class HandoffResult(BaseModel):
    ticket_id: int
    already_open: bool = False
