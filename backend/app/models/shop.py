"""Storefront API schemas: shop accounts, checkout, the customer's own orders (decisions.md)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from backend.app.models.agent import StrictModel, ascii_digits

MAX_LINES = 20
MAX_QTY = 10


class ShopUser(BaseModel):
    """A signed-in shop account, as Supabase Auth reports it."""

    id: UUID
    email: str


class ProfileRequest(StrictModel):
    name: str = Field(min_length=2, max_length=60)
    phone: str
    city: str = Field(min_length=2, max_length=40)

    @field_validator("phone", mode="before")
    @classmethod
    def _normalize_phone(cls, v: Any) -> str:
        digits = re.sub(r"[\s-]", "", ascii_digits(str(v)))
        if digits.startswith("+88"):
            digits = digits[3:]
        if not re.fullmatch(r"01[3-9]\d{8}", digits):
            raise ValueError("a Bangladeshi mobile number")
        return digits


class Profile(BaseModel):
    name: str
    phone: str
    email: str
    city: str


class CheckoutItem(StrictModel):
    product_id: int = Field(gt=0)
    qty: int = Field(ge=1, le=MAX_QTY)


class CheckoutRequest(StrictModel):
    items: list[CheckoutItem] = Field(min_length=1, max_length=MAX_LINES)
    address: str = Field(min_length=5, max_length=200)
    payment_method: Literal["cod", "bkash", "nagad"]
    expected_total_bdt: int | None = Field(default=None, ge=0, strict=True)

    @field_validator("items")
    @classmethod
    def _one_line_per_product(cls, items: list[CheckoutItem]) -> list[CheckoutItem]:
        if len({i.product_id for i in items}) != len(items):
            raise ValueError("each product once; use qty for more")
        return items


class ShopOrder(BaseModel):
    id: str
    status: str
    payment_method: str
    payment_status: str
    total_bdt: int
    items: list[dict[str, Any]]
    address: str
    courier_status: str | None
    created_at: datetime


class OrderPlaced(BaseModel):
    order: ShopOrder
    already_placed: bool = False
