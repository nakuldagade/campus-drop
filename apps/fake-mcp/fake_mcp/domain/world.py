"""Per-user fake state: the Food cart, orders, payments, Dineout carts/bookings, Scenes carts."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

_ids = itertools.count(100_001)


def new_id(prefix: str) -> str:
    return f"{prefix}-{next(_ids)}"


@dataclass
class CartLine:
    menu_item_id: str
    quantity: int
    variants: list[dict[str, Any]] = field(default_factory=list)
    variants_v2: list[dict[str, Any]] = field(default_factory=list)
    addons: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class FoodCart:
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    lines: list[CartLine] = field(default_factory=list)
    coupon: str | None = None


@dataclass
class Order:
    order_id: str
    server: str
    status: str
    placed_at: float
    total: float
    restaurant_id: str = ""
    restaurant_name: str = ""
    payment_method: str = "Cash"
    items: list[dict[str, Any]] = field(default_factory=list)
    track_step: int = 0
    track_start: float | None = None  # when the tracking timeline starts (placed or paid)
    cart_id: str = ""
    address_id: str = ""


@dataclass
class Payment:
    paas_id: str
    order_id: str
    server: str
    cart_id: str = ""
    planned: str | None = None  # FAILED / REFUND-INITIATED / STUCK / NEEDS_CONFIRM
    forced: str | None = None  # SUCCESS / FAILED from the fake pay page
    polls: int = 0
    status: str = "PENDING"
    confirmed: bool = False


@dataclass
class World:
    cart: FoodCart | None = None
    orders: dict[str, Order] = field(default_factory=dict)
    payments: dict[str, Payment] = field(default_factory=dict)
    dineout_carts: dict[str, dict[str, Any]] = field(default_factory=dict)
    event_carts: dict[str, dict[str, Any]] = field(default_factory=dict)
