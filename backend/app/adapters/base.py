"""The shop boundary. Services talk to orders only through this interface (CLAUDE.md rule 11),
so a WooCommerce or Shopify adapter can replace the mock without touching the agent."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID


@dataclass(frozen=True)
class Actor:
    type: Literal["admin", "agent", "system"]
    id: str | None = None
    session_id: UUID | None = None


@dataclass(frozen=True)
class Order:
    id: str
    status: str
    payment_method: str
    total_bdt: int
    items: list[dict[str, Any]]
    address: str
    courier_status: str | None
    locked_until: datetime | None
    payment_status: str = "unpaid"


@dataclass(frozen=True)
class NewOrder:
    """A checked-out cart. Prices and total were computed by the backend from the catalog."""

    customer_id: UUID
    items: list[dict[str, Any]]
    total_bdt: int
    payment_method: str
    payment_status: str
    status: str
    address: str
    checkout_key: str | None


class ShopAdapter(ABC):
    @abstractmethod
    async def get_order(self, order_id: str, *, for_update: bool = False) -> Order | None: ...

    @abstractmethod
    async def customer_phone(self, order_id: str) -> str | None: ...

    @abstractmethod
    async def customer_email(self, order_id: str) -> str | None: ...

    @abstractmethod
    async def notification_details(self, order_id: str) -> dict[str, Any] | None:
        """Owner-authorized delivery data. Never log or expose to a customer tool."""

    @abstractmethod
    async def set_status(self, order_id: str, status: str, actor: Actor) -> Order:
        """Change the status and write an order_events row for `actor`."""

    @abstractmethod
    async def set_address(self, order_id: str, address: str, actor: Actor) -> Order:
        """Change the delivery address and write an order_events row for `actor`."""

    @abstractmethod
    async def create_order(self, new: NewOrder) -> Order:
        """Place an order (storefront checkout) and write its order_placed event."""

    @abstractmethod
    async def item_stock(self, product_id: int, *, for_update: bool = False) -> int | None: ...

    @abstractmethod
    async def set_item_quantity(
        self, order: Order, product_id: int, qty: int, actor: Actor
    ) -> Order:
        """Update stock, items and total together, preserving the order's unit prices."""

    @abstractmethod
    async def record_approval_decision(
        self, order_id: str, kind: str, amount_bdt: int | None, status: str, actor: Actor
    ) -> None:
        """Write a staff decision on a refund or discount request as an order_events row.
        A real shop adapter would also issue the refund or discount here, on approval only."""

    @abstractmethod
    async def record_failed_verification(
        self, order_id: str, *, max_failures: int, window: timedelta, lock_for: timedelta
    ) -> tuple[int, bool]:
        """Count a failure in the current window; returns (failures, locked_now)."""

    @abstractmethod
    async def clear_failed_verifications(self, order_id: str) -> None: ...
