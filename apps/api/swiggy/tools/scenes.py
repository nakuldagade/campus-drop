"""Typed async wrappers for the Swiggy Scenes server (`/scenes`). Prepaid only (no COD).

Output shapes follow docs/swiggy-live-samples-2026-12-16.md: discover cards carry display
strings; `list_event_shows` returns `eventShowListing` with string show ids (create_event_cart
wants `int(id)`), `show_time_unix` passed through unchanged, protobuf Money
`{currencyCode, units: "349", nanos}` and HTML `tnc`.

Retry classes: reads and `create_event_cart` are "safe" (ADR 0016); `place_event_order` is
"never".
"""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING, Any, Literal

from pydantic import AliasChoices, Field

from swiggy.errors import SwiggyClientError
from swiggy.tools import ToolModel, parse, tool
from swiggy.tools.food import PaymentOptions

if TYPE_CHECKING:
    from swiggy.client import SwiggyMcp

SERVER = "scenes"

DISCOVER = tool(SERVER, "discover_events", "safe")
COLLECTION = tool(SERVER, "get_events_collection", "safe")
SEARCH = tool(SERVER, "search_events", "safe")
DETAILS = tool(SERVER, "get_event_details", "safe")
SHOWS = tool(SERVER, "list_event_shows", "safe")
CREATE_CART = tool(SERVER, "create_event_cart", "safe")
PAYMENT_OPTIONS = tool(SERVER, "get_payment_options", "safe")
PLACE = tool(SERVER, "place_event_order", "never")
BOOKING_STATUS = tool(SERVER, "get_event_booking_status", "safe")

ON_SALE = "ENTITIES_DISCOVERY_STATE_ON_SALE"
_TAG = re.compile(r"<[^>]+>")


def _f(*names: str, default: Any = None) -> Any:
    return Field(default=default, validation_alias=AliasChoices(*names))


class Money(ToolModel):
    """Protobuf Money; `units` is a string on live. paise = units * 100 + nanos // 10^7."""

    currency_code: str | None = _f("currencyCode")
    units: str | int = "0"
    nanos: int = 0

    @property
    def paise(self) -> int:
        try:
            units = int(self.units)
        except ValueError:
            raise SwiggyClientError() from None
        if self.nanos % 10_000_000:
            raise SwiggyClientError()  # sub-paise amount
        return units * 100 + self.nanos // 10_000_000


class EventCard(ToolModel):
    event_id: str = Field(validation_alias=AliasChoices("eventId", "id"))
    name: str | None = _f("eventName", "title", "name")
    venue_name: str | None = _f("venueName", "venue")
    area: str | None = _f("area", "locality")
    date_text: str | None = _f("date", "upcomingDate")
    price_text: Any = _f("price")
    venue_id: str | None = _f("venueId")


class Discover(ToolModel):
    events: list[EventCard] = Field(default_factory=list)
    collection_chips: list[dict[str, Any]] = _f("collectionChips", "collections", default=[])


class EventList(ToolModel):
    events: list[EventCard] = _f("events", "suggestions", default=[])


class TicketPrice(ToolModel):
    price: Money | None = None
    discounted_price: Money | None = _f("discountedPrice")
    cover_charge: Money | None = _f("coverCharge")


class Ticket(ToolModel):
    id: str = Field(validation_alias=AliasChoices("id", "ticketId"))
    name: str | None = None
    available_inventory: int | None = _f("availableInventory")
    price: TicketPrice | None = None
    tnc: str | None = None
    status: str | None = None

    @property
    def price_paise(self) -> int | None:
        """What the buyer pays: the discounted price when present, else the list price."""
        if self.price is None:
            return None
        money = self.price.discounted_price or self.price.price
        return money.paise if money else None

    @property
    def tnc_text(self) -> str | None:
        """Terms as plain text (live sends HTML; never render it as markup)."""
        if self.tnc is None:
            return None
        return " ".join(html.unescape(_TAG.sub(" ", self.tnc)).split())

    @property
    def available(self) -> bool:
        return (self.available_inventory or 0) > 0


class Show(ToolModel):
    id: str = Field(validation_alias=AliasChoices("id", "showId"))
    venue: dict[str, Any] | None = None
    tickets: list[Ticket] = Field(default_factory=list)
    status: str | None = None
    show_time_unix: int
    show_time_ist: str | None = None
    time_range: dict[str, Any] | None = _f("timeRange")

    @property
    def show_id(self) -> int:
        """create_event_cart wants a number."""
        return int(self.id)

    @property
    def venue_id(self) -> str | None:
        value = (self.venue or {}).get("venueId")
        return None if value is None else str(value)

    @property
    def on_sale(self) -> bool:
        return self.status == ON_SALE


class DateGroup(ToolModel):
    date: Any = None
    event_show: list[Show] = _f("eventShow", default=[])


class ShowListingBody(ToolModel):
    date_grouped_event_show: list[DateGroup] = _f("dateGroupedEventShow", default=[])
    venue_details: list[dict[str, Any]] = _f("venueDetails", default=[])
    event_info: dict[str, Any] | None = _f("eventInfo")


class ShowListing(ToolModel):
    event_show_listing: ShowListingBody = _f("eventShowListing", default=ShowListingBody())

    @property
    def shows(self) -> list[Show]:
        return [s for g in self.event_show_listing.date_grouped_event_show for s in g.event_show]


class EventCart(ToolModel):
    cart_key: str = Field(validation_alias=AliasChoices("cartKey", "cart_key"))
    checkout_mode: Literal["FREE", "UPI", "UNAVAILABLE"] | str = _f(
        "checkoutMode", default="UNAVAILABLE"
    )
    total_amount: Money | None = _f("totalAmount")


class EventOrderResult(ToolModel):
    status: str = "UNKNOWN"
    order_id: str | None = _f("orderId", "order_id")
    paas_id: str | None = _f("paasId", "paas_id")
    upi_intent_url: str | None = _f("upiIntentUrl")
    is_qr_flow: bool | None = _f("isQrFlow")
    max_poll_ms: int | None = _f("maxTimeToPollForInMs")
    total_amount: Money | None = _f("totalAmount")

    @property
    def pending_payment(self) -> bool:
        return self.status.upper() == "PENDING_PAYMENT" or self.paas_id is not None


class EventBookingStatus(ToolModel):
    order_id: str | None = _f("orderId", "order_id")
    status: str = "unknown"

    @property
    def state(self) -> str:
        return self.status.strip().lower() or "unknown"


def _loc(latitude: float | None, longitude: float | None, address_id: str | None) -> dict[str, Any]:
    return {"latitude": latitude, "longitude": longitude, "addressId": address_id}


async def discover_events(
    mcp: SwiggyMcp,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    address_id: str | None = None,
) -> Discover:
    payload = await DISCOVER.call(mcp, _loc(latitude, longitude, address_id))
    return parse(Discover, payload, tool_name=DISCOVER.name)


async def get_events_collection(
    mcp: SwiggyMcp,
    *,
    collection_identifier: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> EventList:
    payload = await COLLECTION.call(
        mcp,
        {"collectionIdentifier": collection_identifier, **_loc(latitude, longitude, None)},
    )
    return parse(EventList, payload, tool_name=COLLECTION.name)


async def search_events(
    mcp: SwiggyMcp,
    *,
    query: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> EventList:
    """At most 4 suggestions; for a named artist or show only."""
    payload = await SEARCH.call(mcp, {"query": query, **_loc(latitude, longitude, None)})
    return parse(EventList, payload, tool_name=SEARCH.name)


async def get_event_details(
    mcp: SwiggyMcp,
    *,
    event_id: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> EventCard:
    payload = await DETAILS.call(mcp, {"eventId": event_id, **_loc(latitude, longitude, None)})
    return parse(EventCard, payload, tool_name=DETAILS.name)


async def list_event_shows(
    mcp: SwiggyMcp,
    *,
    event_id: str,
    venue_id: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> ShowListing:
    payload = await SHOWS.call(
        mcp,
        {"eventId": event_id, "venueId": venue_id, **_loc(latitude, longitude, None)},
    )
    return parse(ShowListing, payload, tool_name=SHOWS.name)


async def create_event_cart(
    mcp: SwiggyMcp,
    *,
    venue_id: str,
    show: Show,
    ticket_id: str,
    guest_count: int,
    latitude: float,
    longitude: float,
) -> EventCart:
    payload = await CREATE_CART.call(
        mcp,
        {
            "venueId": venue_id,
            "showId": show.show_id,
            "ticketId": ticket_id,
            "showTime": show.show_time_unix,
            "guestCount": guest_count,
            "latitude": latitude,
            "longitude": longitude,
        },
    )
    return parse(EventCart, payload, tool_name=CREATE_CART.name)


async def get_payment_options(mcp: SwiggyMcp, *, cart_key: str) -> PaymentOptions:
    payload = await PAYMENT_OPTIONS.call(mcp, {"cartKey": cart_key})
    return parse(PaymentOptions, payload, tool_name=PAYMENT_OPTIONS.name)


async def place_event_order(
    mcp: SwiggyMcp,
    *,
    cart_key: str,
    payment_method: Literal["UPI", "FREE"],
    free_echo: dict[str, Any] | None = None,
    generate_upi_qr: bool | None = None,
    intent_app: str | None = None,
) -> EventOrderResult:
    """**Human-only in live mode. Never auto-retried.** FREE requires `free_echo` with venueId,
    showId, ticketId, showTime, guestCount, latitude and longitude from create_event_cart."""
    args: dict[str, Any] = {
        "cartKey": cart_key,
        "paymentMethod": payment_method,
        "generateUPIQR": generate_upi_qr,
        "intentApp": intent_app,
    }
    if payment_method == "FREE":
        args.update(free_echo or {})
    payload = await PLACE.call(mcp, args)
    return parse(EventOrderResult, payload, tool_name=PLACE.name)


async def get_event_booking_status(mcp: SwiggyMcp, *, order_id: str) -> EventBookingStatus:
    payload = await BOOKING_STATUS.call(mcp, {"orderId": order_id})
    return parse(EventBookingStatus, payload, tool_name=BOOKING_STATUS.name)
