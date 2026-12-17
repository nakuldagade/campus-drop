"""Ninja schemas for the M1 drop API (contract: docs/api-contract-m1.md)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from ninja import Schema
from pydantic import ConfigDict, Field, field_validator

from campus.schemas import BatchingOut, DropSummary, PickupPointOut

RoomStatusLit = Literal[
    "DRAFT", "LOCKED", "SYNCED", "AWAITING_CONFIRM", "PLACING", "PENDING_PAYMENT", "PLACED",
    "TRACKING", "AT_POINT", "HANDED_OVER", "CART_CHANGED", "FAILED", "CANCELLED",
]  # fmt: skip
PaymentMethodLit = Literal["COD", "UPI"]
CapState = Literal["ok", "warn", "blocked"]
CAP_PAISE = 100000
CODE_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{6}$")
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class StrictIn(Schema):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------------------ discovery
class AddressOut(Schema):
    id: str
    label: str | None
    summary: str
    is_default: bool
    distance_m: int | None
    near_campus: bool | None


class AddressesOut(Schema):
    addresses: list[AddressOut]
    page: int
    has_more: bool
    campus_hint: str


class RestaurantOut(Schema):
    id: str
    name: str
    cuisines: list[str]
    rating_text: str | None
    eta_text: str | None
    distance_text: str | None
    cost_for_two_text: str | None
    veg_only: bool | None


class RestaurantsOut(Schema):
    restaurants: list[RestaurantOut]
    next_offset: int | None
    radius_m: int
    powered_by_swiggy: Literal[True] = True


class MenuItemOut(Schema):
    id: str
    name: str
    description: str | None
    price_paise: int
    is_veg: bool | None
    in_stock: bool
    customisable: bool
    orderable: bool
    default_variation_text: str | None = None  # names of the default choices sent with the item


class MenuCategoryOut(Schema):
    name: str
    items: list[MenuItemOut]


class MenuRestaurantOut(Schema):
    id: str
    name: str
    is_open: bool


class MenuOut(Schema):
    restaurant: MenuRestaurantOut
    categories: list[MenuCategoryOut]
    page: int
    has_more: bool
    powered_by_swiggy: Literal[True] = True


class RestaurantRefOut(Schema):
    id: str
    name: str


class MenuSearchItemOut(MenuItemOut):
    restaurant: RestaurantRefOut


class MenuSearchOut(Schema):
    items: list[MenuSearchItemOut]
    next_offset: int | None
    powered_by_swiggy: Literal[True] = True


# ------------------------------------------------------------------------------ cart / room
class SyncedItemOut(Schema):
    menu_item_id: str
    name: str
    quantity: int
    subtotal_paise: int


class FeeOut(Schema):
    key: str
    label: str
    amount_paise: int


class PricingOut(Schema):
    item_total_paise: int
    item_total_basis: Literal["post_discount", "pre_discount", "unknown"]
    fees: list[FeeOut]
    to_pay_paise: int


class SyncedCouponOut(Schema):
    code: str
    title: str | None
    discount_paise: int
    state: Literal["applied", "suggested"]


class CartCapOut(Schema):
    cap_paise: Literal[100000] = 100000
    state: CapState


class SyncedCartOut(Schema):
    synced_at: datetime
    items: list[SyncedItemOut]
    pricing: PricingOut
    coupon: SyncedCouponOut | None
    cap: CartCapOut
    powered_by_swiggy: Literal[True] = True


class RoomMemberOut(Schema):
    member_id: UUID
    display_name: str
    is_host: bool
    items_subtotal_paise: int
    line_count: int


class CartLineOut(Schema):
    member_id: UUID
    menu_item_id: str
    name: str
    is_veg: bool | None
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class EstimateOut(Schema):
    items_total_paise: int
    cap_paise: Literal[100000] = 100000
    cap_ratio_bp: int
    cap_state: CapState
    basis: Literal["menu_prices"] = "menu_prices"


class HostRefOut(Schema):
    member_id: UUID | None
    display_name: str


class MeRefOut(Schema):
    member_id: UUID
    is_host: bool


class RoomState(Schema):
    id: UUID
    code: str
    invite_path: str
    version: int
    status: RoomStatusLit
    drop: DropSummary
    seconds_to_cutoff: int
    restaurant: RestaurantRefOut
    host: HostRefOut
    me: MeRefOut
    members: list[RoomMemberOut]
    lines: list[CartLineOut]
    estimate: EstimateOut
    synced_cart: SyncedCartOut | None
    payment_method: PaymentMethodLit | None
    current_order_id: UUID | None
    split_from_code: str | None
    cart_replace_notice: str
    updated_at: datetime


class RoomPreview(Schema):
    code: str
    status: RoomStatusLit
    restaurant: RestaurantRefOut
    host_display_name: str
    member_count: int
    drop: DropSummary
    joinable: bool


class RoomGetOut(Schema):
    preview: RoomPreview
    state: RoomState | None


class MineRoomOut(Schema):
    code: str
    status: RoomStatusLit
    is_host: bool
    restaurant_name: str
    drop: DropSummary
    current_order_id: UUID | None
    updated_at: datetime


class MineOut(Schema):
    rooms: list[MineRoomOut]


# ------------------------------------------------------------------------------ inputs
class RoomCreateIn(StrictIn):
    drop_id: UUID
    restaurant_id: Annotated[str, Field(pattern=ID_PATTERN)]
    address_id: Annotated[str, Field(pattern=ID_PATTERN)]
    replace_swiggy_cart_ack: bool
    split_from_code: str | None = None
    move_my_lines: bool | None = None

    @field_validator("split_from_code")
    @classmethod
    def _norm_code(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else value


class LineIn(StrictIn):
    menu_item_id: Annotated[str, Field(pattern=ID_PATTERN)]
    quantity: Annotated[int, Field(ge=1, le=20)]


class LinesPutIn(StrictIn):
    member_id: UUID | None = None
    lines: Annotated[list[LineIn], Field(max_length=30)]

    @field_validator("lines")
    @classmethod
    def _unique(cls, value: list[LineIn]) -> list[LineIn]:
        if len({line.menu_item_id for line in value}) != len(value):
            raise ValueError("menu_item_id values must be unique")
        return value


class SyncIn(StrictIn):
    replace_swiggy_cart_ack: bool


class CouponIn(StrictIn):
    code: Annotated[str, Field(min_length=1, max_length=64)] | None
    payment_method: PaymentMethodLit


class ConfirmationIn(StrictIn):
    payment_method: PaymentMethodLit
    expected_to_pay_paise: Annotated[int, Field(ge=0)]
    expected_version: Annotated[int, Field(ge=1)]


class PlaceIn(StrictIn):
    confirmation_token: Annotated[str, Field(min_length=10, max_length=2000)]


class HostVpaIn(StrictIn):
    vpa: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{2,256}@[A-Za-z]{2,64}$")] | None


class HandoverIn(StrictIn):
    kind: Literal["drop_order"] = "drop_order"
    drop_id: UUID
    code: Annotated[str, Field(pattern=r"^[0-9]{4}$")]


# ------------------------------------------------------------------------------ coupons etc.
class CouponOut(Schema):
    code: str
    title: str
    description: str | None
    discount_paise: int | None
    applicable: bool
    valid_for: list[PaymentMethodLit] | None


class CouponsOut(Schema):
    payment_method: PaymentMethodLit
    best: CouponOut | None
    coupons: list[CouponOut]
    hidden_for_cod: int
    powered_by_swiggy: Literal[True] = True


class PaymentOptionsOut(Schema):
    cod: bool
    upi: bool
    upi_flow: Literal["bridge_qr"] | None
    default: PaymentMethodLit
    any_available: bool


class SharePreviewOut(Schema):
    member_id: UUID
    display_name: str
    amount_due_paise: int


class ConfirmationSummaryOut(Schema):
    restaurant_name: str
    payment_method: PaymentMethodLit
    drop: DropSummary
    items: list[SyncedItemOut]
    pricing: PricingOut
    coupon: SyncedCouponOut | None
    shares_preview: list[SharePreviewOut]
    late_warning: bool
    cancel_note: Literal["To cancel after placing, use the Swiggy app."] = (
        "To cancel after placing, use the Swiggy app."
    )


class ConfirmationOut(Schema):
    confirmation_token: str
    expires_at: datetime
    room_version: int
    summary: ConfirmationSummaryOut


# ------------------------------------------------------------------------------ orders
PaymentStateLit = Literal[
    "pending", "paid", "failed", "cancelled", "refund_initiated", "cart_changed", "unresolved"
]


class PaymentOut(Schema):
    state: PaymentStateLit
    bridge_url: str | None
    next_poll_after_ms: int | None
    deadline_at: datetime | None
    message: str


class PlaceOut(Schema):
    order_id: UUID
    room_status: RoomStatusLit
    payment: PaymentOut | None
    message: str


class PricingSnapshotOut(Schema):
    items: list[SyncedItemOut]
    pricing: PricingOut
    coupon: SyncedCouponOut | None


class PickupOut(Schema):
    code: str | None
    point: PickupPointOut
    drop: DropSummary


class OrderOut(Schema):
    id: UUID
    room_code: str
    room_status: RoomStatusLit
    is_host: bool
    restaurant_name: str
    payment_method: PaymentMethodLit
    placed_at: datetime | None
    pricing_snapshot: PricingSnapshotOut
    pickup: PickupOut
    eta_text: str | None
    swiggy_status_text: str | None
    handed_over_at: datetime | None
    swiggy_order_ref: str | None
    payment: PaymentOut | None
    checking: bool
    powered_by_swiggy: Literal[True] = True


class PaymentStatusOut(Schema):
    order_id: UUID
    room_status: RoomStatusLit
    payment: PaymentOut


class TrackOut(Schema):
    order_id: UUID
    room_status: RoomStatusLit
    swiggy_status_text: str | None
    eta_text: str | None
    track_url: str | None
    fetched_at: datetime
    cached: bool
    next_poll_after_ms: int
    powered_by_swiggy: Literal[True] = True


class SplitEntryOut(Schema):
    member_id: UUID
    display_name: str
    is_host: bool
    items_subtotal_paise: int
    extras_share_signed_paise: int
    amount_due_paise: int
    status: Literal["due", "marked_paid", "confirmed"]
    marked_paid_at: datetime | None
    confirmed_at: datetime | None
    upi_link: str | None


class SplitOut(Schema):
    order_id: UUID
    to_pay_paise: int
    items_total_paise: int
    extras_signed_paise: int
    rule: Literal["items_plus_equal_extras", "proportional_fallback"]
    host_vpa_set: bool
    entries: list[SplitEntryOut]
    note: Literal["Campus Drop never moves money. Settle with your host directly."] = (
        "Campus Drop never moves money. Settle with your host directly."
    )


# ------------------------------------------------------------------------------ marshal
class MarshalOrderOut(Schema):
    order_id: UUID
    short_ref: str
    host_first_name: str
    member_count: int
    item_count: int
    room_status: RoomStatusLit
    eta_text: str | None
    placed_at: datetime
    handed_over_at: datetime | None


class MarshalCountsOut(Schema):
    placed: int
    at_point: int
    handed_over: int


class MarshalQueueOut(Schema):
    drop: DropSummary | None
    generated_at: datetime
    orders: list[MarshalOrderOut]
    counts: MarshalCountsOut
    batching: BatchingOut


class HandoverOut(Schema):
    order_id: UUID
    short_ref: str
    host_first_name: str
    item_count: int
    handed_over_at: datetime
