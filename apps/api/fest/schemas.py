"""Ninja schemas for the M3 Fest API (contract: docs/api-contract-m3.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from ninja import Schema
from pydantic import ConfigDict, Field, model_validator

from campus.schemas import PickupPointOut

ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
ExternalId = Annotated[str, Field(pattern=ID_PATTERN)]
Guests = Annotated[int, Field(ge=1, le=20)]
ScenesStatusLit = Literal[
    "draft", "placing", "pending_payment", "confirmed",
    "failed", "cancelled", "refund_initiated", "unknown",
]  # fmt: skip
DineoutStatusLit = Literal["draft", "placing", "confirmed", "failed", "cancelled", "unknown"]
PreorderStatusLit = Literal["placed", "collected", "cancelled"]


class StrictIn(Schema):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------------------ event and passes
class CampusOut(Schema):
    code: str
    name: str


class ScheduleItemOut(Schema):
    id: UUID
    starts_at: datetime
    ends_at: datetime
    title: str
    location: str


class RegistrationOut(Schema):
    open: bool
    opens_at: datetime
    closes_at: datetime
    capacity: int
    issued: int
    remaining: int


class VerifyKeyOut(Schema):
    kid: str
    alg: Literal["Ed25519"]
    public_key_b64url: str


class ScenesListingOut(Schema):
    available: Literal[False]
    label: Literal["Needs Swiggy integration"]
    detail: str


class PassOut(Schema):
    id: UUID
    event_slug: str
    event_name: str
    holder_name: str
    short_code: str
    qr_payload: str
    valid_from: datetime
    valid_until: datetime
    issued_at: datetime
    checked_in_at: datetime | None
    revoked: bool


class EventOut(Schema):
    slug: str
    name: str
    campus: CampusOut
    starts_on: str
    ends_on: str
    venue: str
    schedule: list[ScheduleItemOut]
    registration: RegistrationOut
    my_pass: PassOut | None
    verify_keys: list[VerifyKeyOut]
    scenes_listing: ScenesListingOut


class PassesOut(Schema):
    passes: list[PassOut]


class VerifyIn(StrictIn):
    token: Annotated[str, Field(min_length=1, max_length=1024)] | None = None
    short_code: Annotated[str, Field(min_length=8, max_length=16)] | None = None
    check_in: bool = True
    scanned_at: datetime | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> VerifyIn:
        if (self.token is None) == (self.short_code is None):
            raise ValueError("Send exactly one of token or short_code.")
        if self.scanned_at is not None and self.scanned_at.tzinfo is None:
            raise ValueError("scanned_at needs a timezone.")
        return self


class VerifyOut(Schema):
    valid: bool
    reason: Literal[
        "ok", "already_checked_in", "bad_signature", "unknown_key", "expired",
        "not_yet_valid", "wrong_event", "revoked", "not_found",
    ]  # fmt: skip
    holder_first_name: str | None
    event_slug: str | None
    checked_in_at: datetime | None
    first_check_in: bool


# ------------------------------------------------------------------------------ food court
class ItemOut(Schema):
    id: UUID
    name: str
    price_paise: int
    is_veg: bool
    available: bool


class VendorOut(Schema):
    id: UUID
    name: str
    description: str
    is_open: bool
    items: list[ItemOut]


class PickupSlotOut(Schema):
    id: UUID
    starts_at: datetime
    ends_at: datetime
    cutoff_at: datetime
    pickup_point: PickupPointOut
    remaining: int


class VendorsOut(Schema):
    label: str
    vendors: list[VendorOut]
    slots: list[PickupSlotOut]


class PreorderLineIn(StrictIn):
    item_id: UUID
    quantity: Annotated[int, Field(ge=1, le=10)]


class PreorderIn(StrictIn):
    vendor_id: UUID
    slot_id: UUID
    lines: Annotated[list[PreorderLineIn], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def _unique_items(self) -> PreorderIn:
        if len({line.item_id for line in self.lines}) != len(self.lines):
            raise ValueError("Each item may appear once.")
        return self


class VendorRefOut(Schema):
    id: UUID
    name: str


class SlotRefOut(Schema):
    id: UUID
    starts_at: datetime
    ends_at: datetime
    pickup_point: PickupPointOut


class PreorderLineOut(Schema):
    item_id: UUID
    name: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class PreorderOut(Schema):
    id: UUID
    vendor: VendorRefOut
    slot: SlotRefOut
    lines: list[PreorderLineOut]
    total_paise: int
    status: PreorderStatusLit
    pickup_code: str | None  # only while placed
    pay_note: str
    label: str
    collected_at: datetime | None


class PreordersOut(Schema):
    preorders: list[PreorderOut]


class FestQueueRowOut(Schema):
    preorder_id: UUID
    vendor_name: str
    first_name: str
    item_count: int
    total_paise: int
    status: PreorderStatusLit
    collected_at: datetime | None


class FestQueueCountsOut(Schema):
    placed: int
    collected: int


class FestQueueOut(Schema):
    slot: SlotRefOut
    generated_at: datetime
    preorders: list[FestQueueRowOut]
    counts: FestQueueCountsOut


class FestHandoverIn(StrictIn):
    slot_id: UUID
    code: Annotated[str, Field(pattern=r"^[0-9]{4}$")]


# ------------------------------------------------------------------------------ scenes
class EventCardOut(Schema):
    id: str
    title: str
    category: str | None
    venue_name: str | None
    date_text: str | None
    price_text: str | None


class CollectionOut(Schema):
    id: str
    name: str


class NearbyOut(Schema):
    source: Literal["discover", "search", "collection"]
    events: list[EventCardOut]
    collections: list[CollectionOut]
    powered_by_swiggy: Literal[True]


class EventInfoOut(Schema):
    id: str
    title: str
    venue_name: str | None
    description: str | None


class TicketOut(Schema):
    ticket_id: str
    name: str
    price_paise: int
    available: bool


class ShowOut(Schema):
    show_id: str
    show_time_ist: str
    show_time: str
    tickets: list[TicketOut]


class ScenesEventOut(Schema):
    event: EventInfoOut
    venue_id: str
    shows: list[ShowOut]
    powered_by_swiggy: Literal[True]


class CartIn(StrictIn):
    event_id: ExternalId
    venue_id: ExternalId
    show_id: Annotated[str, Field(pattern=r"^[0-9]{1,18}$")]
    ticket_id: ExternalId
    show_time: Annotated[str, Field(pattern=r"^[0-9]{1,12}$")]
    guest_count: Guests


class ScenesSummaryOut(Schema):
    event_title: str
    show_time_ist: str
    ticket_name: str
    guest_count: int


class ScenesPaymentOptionsOut(Schema):
    upi: bool


class CartOut(Schema):
    order_ref: UUID
    checkout_mode: Literal["FREE", "UPI", "UNAVAILABLE"]
    amount_paise: int
    summary: ScenesSummaryOut
    payment_options: ScenesPaymentOptionsOut | None
    powered_by_swiggy: Literal[True]


class ScenesConfirmIn(StrictIn):
    order_ref: UUID
    expected_amount_paise: Annotated[int, Field(ge=0)]


class ScenesConfirmSummaryOut(ScenesSummaryOut):
    amount_paise: int
    payment_method: Literal["FREE", "UPI"]


class ScenesConfirmOut(Schema):
    confirmation_token: str
    expires_at: datetime
    summary: ScenesConfirmSummaryOut


class ScenesOrderIn(StrictIn):
    order_ref: UUID
    confirmation_token: Annotated[str, Field(min_length=1, max_length=2048)]


class ScenesPaymentOut(Schema):
    state: Literal["pending", "paid", "failed", "refund_initiated", "cancelled", "unresolved"]
    bridge_url: str | None
    upi_qr_value: str | None
    next_poll_after_ms: int | None
    deadline_at: datetime | None
    message: str


class ScenesPlaceOut(Schema):
    order_ref: UUID
    status: ScenesStatusLit
    payment: ScenesPaymentOut | None
    message: str


class ScenesOrderOut(Schema):
    order_ref: UUID
    status: ScenesStatusLit
    event_title: str
    show_time_ist: str
    guest_count: int
    amount_paise: int
    payment: ScenesPaymentOut | None
    powered_by_swiggy: Literal[True]


class ScenesPaymentStatusOut(Schema):
    order_ref: UUID
    status: ScenesStatusLit
    payment: ScenesPaymentOut | None


# ------------------------------------------------------------------------------ dineout
class RestaurantCardOut(Schema):
    id: str
    name: str
    cuisines: list[str]
    rating_text: str | None
    cost_for_two_text: str | None
    distance_text: str | None
    offers: list[str]


class DineoutSearchOut(Schema):
    restaurants: list[RestaurantCardOut]
    next_offset: int | None
    powered_by_swiggy: Literal[True]


class DineoutRestaurantRefOut(Schema):
    id: str
    name: str


class DealOut(Schema):
    item_id: str
    title: str
    is_free: bool
    booking_price_paise: int
    bookable_here: bool


class DineoutSlotOut(Schema):
    slot_id: str
    reservation_time: int
    display_time: str
    group: str | None
    deals: list[DealOut]


class DineoutDayOut(Schema):
    date: str
    slots: list[DineoutSlotOut]


class DineoutSlotsOut(Schema):
    restaurant: DineoutRestaurantRefOut
    days: list[DineoutDayOut]
    paid_deal_note: str
    powered_by_swiggy: Literal[True]


class DineoutConfirmIn(StrictIn):
    restaurant_id: ExternalId
    slot_id: Annotated[str, Field(pattern=r"^[0-9]{1,18}$")]
    item_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")]
    reservation_time: Annotated[int, Field(ge=0, le=10**11)]
    guest_count: Guests


class DineoutSummaryOut(Schema):
    restaurant_name: str
    date: str
    display_time: str
    guest_count: int
    deal_title: str
    price_paise: int


class DineoutConfirmOut(Schema):
    confirmation_token: str
    expires_at: datetime
    booking_ref: UUID
    summary: DineoutSummaryOut


class DineoutBookIn(StrictIn):
    booking_ref: UUID
    confirmation_token: Annotated[str, Field(min_length=1, max_length=2048)]


class DineoutBookOut(Schema):
    booking_ref: UUID
    status: DineoutStatusLit
    restaurant_name: str
    display_time: str
    guest_count: int
    message: str
    powered_by_swiggy: Literal[True]


class DineoutRowOut(Schema):
    booking_ref: UUID
    status: DineoutStatusLit
    restaurant_name: str
    date: str
    display_time: str
    guest_count: int


class ScenesRowOut(Schema):
    order_ref: UUID
    status: ScenesStatusLit
    event_title: str
    show_time_ist: str
    guest_count: int
    amount_paise: int


class BookingsOut(Schema):
    dineout: list[DineoutRowOut]
    scenes: list[ScenesRowOut]
