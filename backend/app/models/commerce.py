"""Bounded owner operations; never added to the customer agent's tool allowlist."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, model_validator

from backend.app.models.agent import StrictModel


class OfferRequest(StrictModel):
    type: Literal["discount", "free_delivery"]
    percent: int | None = Field(default=None, ge=1, le=100, strict=True)
    all_products: bool = Field(default=False, strict=True)
    product_ids: list[StrictInt] = Field(default_factory=list, max_length=200)
    duration_hours: int | None = Field(default=None, ge=1, le=8760, strict=True)

    @model_validator(mode="after")
    def valid_offer(self):
        if self.all_products == bool(self.product_ids):
            raise ValueError("choose all products or specific product ids")
        if any(type(pid) is not int or pid <= 0 for pid in self.product_ids):
            raise ValueError("positive integer product ids required")
        if len(set(self.product_ids)) != len(self.product_ids):
            raise ValueError("duplicate product ids")
        if (self.type == "discount") != (self.percent is not None):
            raise ValueError("percent is required only for a discount")
        return self


class Offer(BaseModel):
    id: UUID
    type: str
    percent: int | None
    all_products: bool
    product_ids: list[int]
    active: bool
    created_at: datetime
    ends_at: datetime | None


class CatalogProduct(BaseModel):
    id: int
    category: str
    name_bn: str
    name_en: str
    description_bn: str | None
    description_en: str | None
    image_url: str | None
    price_bdt: int
    base_price_bdt: int
    compare_at_bdt: int | None
    rating_demo: float | None
    stock: int
    discount_percent: int
    free_delivery: bool


class OwnerUpdate(StrictModel):
    update_id: StrictInt = Field(ge=0)
    sender_id: StrictInt = Field(gt=0)
    chat_id: StrictInt
    text: str = Field(min_length=1, max_length=1000)
    reply_order_id: str | None = Field(default=None, pattern=r"^DB-[0-9]{5,8}$")
    forwarded: bool = False
