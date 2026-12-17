"""Fake Scenes: discovery with chips, collections, search, details, shows, carts, booking."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from fake_mcp.domain import ToolFailureError, catalog
from fake_mcp.domain.food import _require_upi_choice, get_payment_options, planned_outcome
from fake_mcp.domain.world import Order, Payment, new_id

if TYPE_CHECKING:
    from fake_mcp.domain import CallContext, Handler

IST = timezone(timedelta(hours=5, minutes=30))
SHOW_DAYS = (2, 3, 9)
MAX_SEARCH = 4
FREE_ECHO = ("venueId", "showId", "ticketId", "showTime", "guestCount", "latitude", "longitude")


def _require_event(event_id: str) -> dict[str, Any]:
    ev = catalog.event(event_id)
    if ev is None:
        raise ToolFailureError("Invalid eventId")
    return ev


def _min_price(ev: dict[str, Any]) -> float:
    return float(min(t[2] for t in ev["tickets"]))


def _shows(ev: dict[str, Any], now: float) -> list[dict[str, Any]]:
    base = (
        datetime.fromtimestamp(now, tz=UTC)
        .astimezone(IST)
        .replace(hour=19, minute=0, second=0, microsecond=0)
    )
    out = []
    for idx, days in enumerate(SHOW_DAYS):
        when = base + timedelta(days=days)
        out.append(
            {
                "showId": int(when.strftime("%m%d")) * 10 + idx,
                "venueId": ev["venueId"],
                "show_time_ist": when.strftime("%a, %d %b, %I:%M %p"),
                "show_time_unix": int(when.timestamp()),
                "when": when,
                "tickets": [
                    {"ticketId": tid, "name": name, "price": price, "available": available}
                    for tid, name, price, available in ev["tickets"]
                ],
            }
        )
    return out


def money(rupees: float) -> dict[str, Any]:
    """Protobuf Money as seen live: units is a string."""
    whole = int(rupees)
    return {
        "currencyCode": "INR",
        "units": str(whole),
        "nanos": round((rupees - whole) * 1_000_000_000),
    }


def _card(ev: dict[str, Any], now: float) -> dict[str, Any]:
    """Live discover card: display strings for date and price."""
    first = _shows(ev, now)[0]
    low = _min_price(ev)
    return {
        "eventId": ev["eventId"],
        "eventName": ev["title"],
        "venueName": ev["venue"],
        "area": ev["locality"],
        "date": first["when"].strftime("%a, %d %b onwards"),
        "price": "Free" if low == 0 else f"Starts at ₹{int(low)}",
    }


def discover_events(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    return {
        "events": [_card(e, ctx.now) for e in catalog.EVENTS],
        "collectionChips": [dict(c) for c in catalog.EVENT_CHIPS],
    }


def get_events_collection(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    chip = args["collectionIdentifier"]
    if chip not in {c["id"] for c in catalog.EVENT_CHIPS}:
        raise ToolFailureError("Invalid collectionIdentifier")
    return {
        "collectionIdentifier": chip,
        "events": [_card(e, ctx.now) for e in catalog.EVENTS if chip in e["genres"]],
    }


def search_events(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    query = str(args["query"]).lower()
    found = [e for e in catalog.EVENTS if query in e["title"].lower()]  # ≤ 4 suggestions
    return {"suggestions": [_card(e, ctx.now) for e in found[:MAX_SEARCH]]}


def get_event_details(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    """Shape not sampled live; mirrors the card plus venueId and upcomingDate."""
    ev = _require_event(args["eventId"])
    card = _card(ev, ctx.now)
    return {
        **card,
        "venueId": ev["venueId"],
        "upcomingDate": card["date"],
        "description": "A fictional event used by the fake server.",
    }


def _listing_show(show: dict[str, Any]) -> dict[str, Any]:
    start = show["when"].astimezone(UTC)
    end = start + timedelta(hours=2)
    return {
        "id": str(show["showId"]),  # live: string; create_event_cart wants int(id)
        "timeRange": {
            "startTime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "venue": {"venueId": show["venueId"]},
        "maxAvailableInventory": 50,
        "tickets": [
            {
                "id": t["ticketId"],
                "name": t["name"],
                "availableInventory": 50 if t["available"] else 0,
                "price": {
                    "price": money(t["price"]),
                    "discountedPrice": money(t["price"]),
                    "coverCharge": money(0),
                },
                "tnc": "<p>Fixture terms: entry 30 minutes before the show.</p>",
                "status": "TICKET_STATUS_AVAILABLE" if t["available"] else "TICKET_STATUS_SOLD_OUT",
            }
            for t in show["tickets"]
        ],
        "purchaseRules": {"allowedCovers": {"min": 1, "max": 10}, "allowedType": "COVERS"},
        "status": "ENTITIES_DISCOVERY_STATE_ON_SALE",
        "show_time_unix": show["show_time_unix"],
        "show_time_ist": show["show_time_ist"],
    }


def list_event_shows(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    """Live shape: eventShowListing{dateSummary, venueDetails, dateGroupedEventShow, eventInfo}."""
    ev = _require_event(args["eventId"])
    shows = _shows(ev, ctx.now) if args.get("venueId") in (None, ev["venueId"]) else []
    groups: dict[str, list[dict[str, Any]]] = {}
    for show in shows:
        groups.setdefault(show["when"].strftime("%Y-%m-%d"), []).append(_listing_show(show))
    return {
        "eventShowListing": {
            "dateSummary": [
                {
                    "date": {"year": int(d[:4]), "month": int(d[5:7]), "day": int(d[8:])},
                    "totalAvailableInventory": 50,
                    "status": "AVAILABLE",
                }
                for d in groups
            ],
            "venueDetails": [
                {
                    "id": ev["venueId"],
                    "name": ev["venue"],
                    "location": {"latLng": {"latitude": 19.11, "longitude": 72.84}},
                    "address": f"Fixture Road, {ev['locality']}",
                    "distance": 1200,
                    "localityDisplayName": ev["locality"],
                }
            ],
            "dateGroupedEventShow": [{"date": d, "eventShow": rows} for d, rows in groups.items()],
            "eventInfo": {"id": ev["eventId"], "name": ev["title"], "languages": ["English"]},
        },
        "status": {"code": 0, "message": "OK"},
    }


def _find_ticket(args: dict[str, Any], ctx: CallContext) -> tuple[dict[str, Any], dict[str, Any]]:
    for ev in catalog.EVENTS:
        if ev["venueId"] != args["venueId"]:
            continue
        for show in _shows(ev, ctx.now):
            if show["showId"] != int(args["showId"]):
                continue
            if show["show_time_unix"] != int(args["showTime"]):
                raise ToolFailureError("showTime does not match the show")
            for ticket in show["tickets"]:
                if ticket["ticketId"] == args["ticketId"]:
                    return ev, ticket
    raise ToolFailureError("Invalid show or ticket")


def create_event_cart(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    ev, ticket = _find_ticket(args, ctx)
    if not ticket["available"]:
        mode = "UNAVAILABLE"
    elif ticket["price"] == 0:
        mode = "FREE"
    else:
        mode = "UPI"
    key = new_id("evkey-fx")
    amount = float(ticket["price"]) * int(args["guestCount"])
    ctx.world.event_carts[key] = {
        **{k: args[k] for k in FREE_ECHO},
        "eventId": ev["eventId"],
        "title": ev["title"],
        "checkoutMode": mode,
        "amount": amount,
    }
    return {"cartKey": key, "checkoutMode": mode, "totalAmount": money(amount)}


def place_event_order(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    cart = ctx.world.event_carts.get(args["cartKey"])
    if cart is None:
        raise ToolFailureError("Invalid cartKey")
    mode = cart["checkoutMode"]
    if mode == "UNAVAILABLE":
        raise ToolFailureError("Tickets are not available for this show")
    if args["paymentMethod"] != mode:
        raise ToolFailureError(f"paymentMethod must be {mode} for this cart")
    if mode == "FREE":
        for key in FREE_ECHO:
            if key not in args or args[key] != cart[key]:
                raise ToolFailureError(f"Missing or mismatched {key} for a FREE order")
        order = Order(
            new_id("ev-ord-fx"), "scenes", "CONFIRMED", ctx.now, 0.0, restaurant_name=cart["title"]
        )
        ctx.world.orders[order.order_id] = order
        del ctx.world.event_carts[args["cartKey"]]
        return {"status": "CONFIRMED", "orderId": order.order_id}
    _require_upi_choice(args, ctx)
    order = Order(
        new_id("ev-ord-fx"),
        "scenes",
        "PENDING_PAYMENT",
        ctx.now,
        cart["amount"],
        restaurant_name=cart["title"],
        payment_method="UPI",
    )
    ctx.world.orders[order.order_id] = order
    payment = Payment(new_id("paas-fx"), order.order_id, "scenes", planned=planned_outcome(ctx))
    ctx.world.payments[payment.paas_id] = payment
    del ctx.world.event_carts[args["cartKey"]]
    return {
        "status": "PENDING_PAYMENT",
        "orderId": order.order_id,
        "paasId": payment.paas_id,
        "upiIntentUrl": f"upi://pay?tr={payment.paas_id}",
        "isQrFlow": args.get("generateUPIQR") is True,
        "maxTimeToPollForInMs": 300000,
        "totalAmount": money(cart["amount"]),
    }


_STATUS = {
    "CONFIRMED": "confirmed",
    "PENDING_PAYMENT": "pending_payment",
    "PAYMENT_FAILED": "failed",
    "CANCELLED": "cancelled",
}


def get_event_booking_status(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    order = ctx.world.orders.get(args["orderId"])
    if order is None or order.server != "scenes":
        raise ToolFailureError("Invalid orderId")
    return {"orderId": order.order_id, "status": _STATUS[order.status]}


HANDLERS: dict[str, Handler] = {
    "discover_events": discover_events,
    "get_events_collection": get_events_collection,
    "search_events": search_events,
    "get_event_details": get_event_details,
    "list_event_shows": list_event_shows,
    "create_event_cart": create_event_cart,
    "get_payment_options": get_payment_options,
    "place_event_order": place_event_order,
    "get_event_booking_status": get_event_booking_status,
}
