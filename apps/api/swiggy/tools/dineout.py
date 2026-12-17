"""Typed async wrappers for the Swiggy Dineout server (`/dineout`).

Inputs follow docs/swiggy-live-tools-2026-12-16.md; output shapes follow
docs/swiggy-live-samples-2026-12-16.md where sampled (search card; slots arrive in
structuredContent, merged by the client) and stay tolerant elsewhere.

Retry classes: reads and `create_cart` are "safe" (ADR 0016: a retry yields a fresh cartKey and
charges nothing); `book_table` is "never". Without an orderId an ambiguous booking cannot be
checked (ADR 0012): see swiggy.services.placement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import AliasChoices, Field

from swiggy.tools import ToolModel, parse, tool
from swiggy.tools.food import PaymentOptions
from swiggy.tools.money import OptionalPaise  # noqa: TC001 (pydantic needs it at runtime)

if TYPE_CHECKING:
    from swiggy.client import SwiggyMcp

SERVER = "dineout"

SEARCH = tool(SERVER, "search_restaurants_dineout", "safe")
DETAILS = tool(SERVER, "get_restaurant_details", "safe")
SLOTS = tool(SERVER, "get_available_slots", "safe")
CREATE_CART = tool(SERVER, "create_cart", "safe")
PAYMENT_OPTIONS = tool(SERVER, "get_payment_options", "safe")
BOOK_TABLE = tool(SERVER, "book_table", "never")
BOOKING_STATUS = tool(SERVER, "get_booking_status", "safe")

BOOKING_FLOW_TOOLS = (
    "search_restaurants_dineout",
    "get_restaurant_details",
    "get_available_slots",
    "book_table",
    "get_booking_status",
)


def _f(*names: str, default: Any = None) -> Any:
    return Field(default=default, validation_alias=AliasChoices(*names))


class DineoutOffer(ToolModel):
    title: str | None = _f("offerTitle", "title")
    description: str | None = _f("offerDescription", "description")


class DineoutRestaurant(ToolModel):
    """Live card: rating `{value: "4.6", count}`, costForTwo and distance as display text."""

    id: str = Field(validation_alias=AliasChoices("id", "restaurantId"))
    name: str
    cuisines: list[str] = _f("cuisine", "cuisines", default=[])
    locality: str | None = None
    area: str | None = None
    rating: Any = None
    cost_for_two: Any = _f("costForTwo", "cost_for_two")
    distance: Any = None
    offers: list[DineoutOffer] = Field(default_factory=list)
    available_deals: list[dict[str, Any]] = _f("availableDeals", default=[])

    @property
    def rating_text(self) -> str | None:
        value = self.rating.get("value") if isinstance(self.rating, dict) else self.rating
        return None if value is None or isinstance(value, bool) else str(value)

    @property
    def cost_for_two_text(self) -> str | None:
        return None if self.cost_for_two is None else str(self.cost_for_two)

    @property
    def distance_text(self) -> str | None:
        return None if self.distance is None else str(self.distance)


class DineoutSearch(ToolModel):
    restaurants: list[DineoutRestaurant] = Field(default_factory=list)
    total: int | None = None
    next_offset: int | None = _f("nextOffset", "next_offset")


class Deal(ToolModel):
    slot_id: int = Field(validation_alias=AliasChoices("slotId", "slot_id"))
    item_id: str = Field(validation_alias=AliasChoices("itemId", "item_id"))
    title: str | None = None
    is_free: bool = _f("isFree", "is_free", default=False)
    booking_price_paise: OptionalPaise = _f("bookingPrice", "booking_price")


class Slot(ToolModel):
    date_str: str | None = _f("dateStr", "date_str")
    reservation_time: int = Field(validation_alias=AliasChoices("reservationTime"))
    display_time: str | None = _f("displayTime")
    slot_group_name: str | None = _f("slotGroupName")
    deals: list[Deal] = Field(default_factory=list)


class Slots(ToolModel):
    restaurant_id: str | None = _f("restaurantId")
    slots: list[Slot] = Field(default_factory=list)


class DineoutCart(ToolModel):
    cart_key: str = Field(validation_alias=AliasChoices("cartKey", "cart_key"))
    amount_paise: OptionalPaise = _f("amount", "totalAmount")


class BookingResult(ToolModel):
    status: str = "UNKNOWN"
    order_id: str | None = _f("orderId", "order_id")
    paas_id: str | None = _f("paasId", "paas_id")
    cart_key: str | None = _f("cartKey")
    amount_paise: OptionalPaise = _f("amount")
    bridge_url: str | None = _f("bridgeUrl")
    polling_interval_ms: int | None = _f("pollingIntervalInMs")
    max_poll_ms: int | None = _f("maxTimeToPollForInMs")

    @property
    def outcome(self) -> Literal["confirmed", "pending_payment", "unknown"]:
        """`unknown` (e.g. PROCESSING) must be resolved with get_booking_status(orderId)."""
        status = self.status.upper()
        if status in {"CONFIRMED", "BOOKED", "SUCCESS"}:
            return "confirmed"
        if status == "PENDING_PAYMENT" or self.paas_id:
            return "pending_payment"
        return "unknown"


class BookingStatus(ToolModel):
    order_id: str | None = _f("orderId", "order_id")
    status: str = "unknown"

    @property
    def state(self) -> str:
        """confirmed, cancelled, completed, pending_payment or unknown (lower case)."""
        return self.status.strip().lower() or "unknown"


async def search_restaurants_dineout(
    mcp: SwiggyMcp,
    *,
    query: str,
    latitude: float,
    longitude: float,
    limit: int | None = None,
    offset: int | None = None,
    filters: list[str] | None = None,
    sort_key: str | None = None,
) -> DineoutSearch:
    payload = await SEARCH.call(
        mcp,
        {
            "query": query,
            "latitude": latitude,
            "longitude": longitude,
            "limit": limit,
            "offset": offset,
            "filters": filters,
            "sortKey": sort_key,
        },
    )
    return parse(DineoutSearch, payload, tool_name=SEARCH.name)


async def get_restaurant_details(
    mcp: SwiggyMcp, *, restaurant_id: str, latitude: float, longitude: float
) -> DineoutRestaurant:
    payload = await DETAILS.call(
        mcp, {"restaurantId": restaurant_id, "latitude": latitude, "longitude": longitude}
    )
    return parse(DineoutRestaurant, payload, tool_name=DETAILS.name)


async def get_available_slots(
    mcp: SwiggyMcp, *, restaurant_id: str, date: str, latitude: float, longitude: float
) -> Slots:
    """7 days from `date` (YYYY-MM-DD). The slot list comes from structuredContent (live)."""
    payload = await SLOTS.call(
        mcp,
        {"restaurantId": restaurant_id, "date": date, "latitude": latitude, "longitude": longitude},
    )
    return parse(Slots, payload, tool_name=SLOTS.name)


async def create_cart(
    mcp: SwiggyMcp,
    *,
    restaurant_id: str,
    slot_id: int,
    item_id: str,
    reservation_time: int,
    guest_count: int,
    latitude: float,
    longitude: float,
) -> DineoutCart:
    """DEAL_TICKET_PURCHASE cart for a paid deal (then get_payment_options, then book_table)."""
    payload = await CREATE_CART.call(
        mcp,
        {
            "restaurantId": restaurant_id,
            "cartType": "DEAL_TICKET_PURCHASE",
            "slotId": slot_id,
            "itemId": item_id,
            "reservationTime": reservation_time,
            "guestCount": guest_count,
            "latitude": latitude,
            "longitude": longitude,
        },
    )
    return parse(DineoutCart, payload, tool_name=CREATE_CART.name)


async def get_payment_options(mcp: SwiggyMcp) -> PaymentOptions:
    """Dineout get_payment_options args were not transcribed live (provisional schema)."""
    payload = await PAYMENT_OPTIONS.call(mcp, {})
    return parse(PaymentOptions, payload, tool_name=PAYMENT_OPTIONS.name)


async def book_table(
    mcp: SwiggyMcp,
    *,
    restaurant_id: str,
    slot_id: int,
    item_id: str,
    reservation_time: int,
    guest_count: int,
    latitude: float,
    longitude: float,
    cart_key: str | None = None,
    generate_upi_qr: bool | None = None,
    intent_app: str | None = None,
) -> BookingResult:
    """**Human-only in live mode. Never auto-retried.** FREE deal: no cart_key, books in one
    step. PAID deal: pass the cart_key from create_cart; paymentMethod becomes UPI."""
    payload = await BOOK_TABLE.call(
        mcp,
        {
            "restaurantId": restaurant_id,
            "slotId": slot_id,
            "itemId": item_id,
            "reservationTime": reservation_time,
            "guestCount": guest_count,
            "latitude": latitude,
            "longitude": longitude,
            "paymentMethod": "UPI" if cart_key else None,
            "cartKey": cart_key,
            "generateUPIQR": generate_upi_qr,
            "intentApp": intent_app,
        },
    )
    return parse(BookingResult, payload, tool_name=BOOK_TABLE.name)


async def get_booking_status(mcp: SwiggyMcp, *, order_id: str) -> BookingStatus:
    payload = await BOOKING_STATUS.call(mcp, {"orderId": order_id})
    return parse(BookingStatus, payload, tool_name=BOOKING_STATUS.name)
