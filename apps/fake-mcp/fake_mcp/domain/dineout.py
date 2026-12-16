"""Fake Dineout: search, details, 7-day slots with FREE and PAID deals, create_cart, book_table."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from fake_mcp.domain import STRUCTURED_KEY, ToolFailureError, catalog
from fake_mcp.domain.food import _require_upi_choice, planned_outcome
from fake_mcp.domain.world import Order, Payment, new_id

if TYPE_CHECKING:
    from fake_mcp.domain import CallContext, Handler

IST = timezone(timedelta(hours=5, minutes=30))
DAYS = 7
FREE_TICKET = "free"
PAID_TICKET = "paid"


def _require_restaurant(restaurant_id: str) -> dict[str, Any]:
    rest = catalog.dineout_restaurant(restaurant_id)
    if rest is None:
        raise ToolFailureError("Invalid restaurantId")
    return rest


def _card(rest: dict[str, Any]) -> dict[str, Any]:
    """Live search card shape (2026-12-16 sample); display strings for rating, cost, distance."""
    offers = []
    deals = []
    if rest["free"]:
        offers.append(
            {"offerTitle": "Flat 10% off", "offerDescription": "On the total bill (fixture)"}
        )
        deals.append({"title": "Table booking (free)", "isFree": True})
    if rest["paid_price"]:
        offers.append(
            {
                "offerTitle": "Pre-book deal",
                "offerDescription": f"Pay ₹{int(rest['paid_price'])}, get 25% off (fixture)",
            }
        )
        deals.append({"title": "Pre-booked deal", "isFree": False})
    return {
        "id": rest["id"],
        "name": rest["name"],
        "cuisine": rest["cuisines"],
        "locality": rest["locality"],
        "area": "Fixture West",
        "rating": {"value": f"{rest['rating']:.1f}", "count": 120},
        "costForTwo": f"₹{rest['costForTwo']} for two",
        "distance": f"{rest['distanceKm']:g} km",
        "highlights": [],
        "offers": offers,
        "bankOffers": [],
        "vendorHighlights": [],
        "availableDeals": deals,
    }


def search_restaurants_dineout(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    query = str(args["query"]).lower()
    rows = [
        r
        for r in catalog.DINEOUT_RESTAURANTS
        if query in r["name"].lower() or any(query in c.lower() for c in r["cuisines"])
    ] or list(catalog.DINEOUT_RESTAURANTS)
    offset = int(args.get("offset", 0))
    limit = int(args.get("limit", 10))
    page = rows[offset : offset + limit]
    return {
        "restaurants": [_card(r) for r in page],
        "message": f"Found {len(rows)} restaurant(s)",
        "latitude": args["latitude"],
        "longitude": args["longitude"],
        "total": len(rows),
        "offset": offset,
        "nextOffset": offset + limit if offset + limit < len(rows) else None,
        "availableFilters": [{"id": "cuisine:Cafe", "label": "Cafe"}],
        "availableSorts": [{"key": "distance", "label": "Distance"}],
    }


def get_restaurant_details(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    rest = _require_restaurant(args["restaurantId"])
    return {
        **_card(rest),
        "address": f"Fixture Street, {rest['locality']}",
        "timings": "12:00 PM - 11:30 PM",
    }


def _slots(rest: dict[str, Any], start: datetime) -> list[dict[str, Any]]:
    out = []
    for day in range(DAYS):
        date = start + timedelta(days=day)
        for idx, (hour, minute, group) in enumerate(catalog.SLOT_TIMES):
            when = date.replace(hour=hour, minute=minute)
            slot_id = int(when.strftime("%m%d")) * 10 + idx
            deals = []
            if rest["free"]:
                deals.append(
                    {
                        "slotId": slot_id,
                        "itemId": f"{rest['id']}-{FREE_TICKET}",
                        "title": "Table booking (free)",
                        "isFree": True,
                        "bookingPrice": 0,
                    }
                )
            if rest["paid_price"]:
                deals.append(
                    {
                        "slotId": slot_id,
                        "itemId": f"{rest['id']}-{PAID_TICKET}",
                        "title": "Pre-booked deal: 25% off",
                        "isFree": False,
                        "bookingPrice": rest["paid_price"],
                    }
                )
            out.append(
                {
                    "dateStr": when.strftime("%Y-%m-%d"),
                    "reservationTime": int(when.timestamp()),
                    "displayTime": when.strftime("%I:%M %p").lstrip("0"),
                    "slotGroupName": group,
                    "deals": deals,
                }
            )
    return out


def get_available_slots(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    rest = _require_restaurant(args["restaurantId"])
    try:
        start = datetime.strptime(args["date"], "%Y-%m-%d").replace(tzinfo=IST)
    except ValueError as exc:
        raise ToolFailureError("Invalid date: use YYYY-MM-DD") from exc
    slots = _slots(rest, start)
    # Live: the text JSON carries only a message; the slot list is in structuredContent.
    return {
        "restaurantId": rest["id"],
        "date": args["date"],
        "message": f"Found {len(slots)} available slot(s)",
        "latitude": args["latitude"],
        "longitude": args["longitude"],
        STRUCTURED_KEY: {"restaurantId": rest["id"], "slots": slots},
    }


def _find_deal(args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    rest = _require_restaurant(args["restaurantId"])
    when = datetime.fromtimestamp(int(args["reservationTime"]), tz=UTC).astimezone(IST)
    start = when.replace(hour=0, minute=0, second=0, microsecond=0)
    for slot in _slots(rest, start)[: len(catalog.SLOT_TIMES)]:
        if slot["reservationTime"] != int(args["reservationTime"]):
            continue
        for deal in slot["deals"]:
            if deal["slotId"] == int(args["slotId"]) and deal["itemId"] == args["itemId"]:
                return rest, deal
    raise ToolFailureError("Invalid slot or deal for this restaurant")


def create_cart(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    if args["cartType"] != "DEAL_TICKET_PURCHASE":
        raise ToolFailureError("Bill payment carts are not supported")
    if not all(k in args for k in ("slotId", "itemId", "reservationTime", "guestCount")):
        raise ToolFailureError("Missing slotId, itemId, reservationTime or guestCount")
    _, deal = _find_deal(args)
    key = new_id("dckey-fx")
    amount = float(deal["bookingPrice"]) * int(args["guestCount"])
    ctx.world.dineout_carts[key] = {
        "restaurantId": args["restaurantId"],
        "slotId": int(args["slotId"]),
        "itemId": args["itemId"],
        "reservationTime": int(args["reservationTime"]),
        "guestCount": int(args["guestCount"]),
        "amount": amount,
    }
    return {"cartKey": key, "amount": amount, "isFree": deal["isFree"]}


def book_table(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    rest, deal = _find_deal(args)
    guests = int(args["guestCount"])
    if deal["isFree"]:
        if args.get("paymentMethod", "Cash") != "Cash":
            raise ToolFailureError("Free deals are booked without payment")
        order = Order(
            new_id("do-ord-fx"),
            "dineout",
            "CONFIRMED",
            ctx.now,
            0.0,
            restaurant_id=rest["id"],
            restaurant_name=rest["name"],
        )
        ctx.world.orders[order.order_id] = order
        if ctx.has("book_timeout_with_order_id"):
            # The booking exists but the response only carries the orderId: status unknown.
            return {"status": "PROCESSING", "orderId": order.order_id}
        return {"status": "CONFIRMED", "orderId": order.order_id, "guestCount": guests}
    if args.get("paymentMethod") != "UPI":
        raise ToolFailureError("This deal needs online payment (UPI)")
    cart = ctx.world.dineout_carts.get(str(args.get("cartKey", "")))
    expected = {k: args[k] for k in ("restaurantId", "itemId")}
    if (
        cart is None
        or any(cart[k] != v for k, v in expected.items())
        or cart["guestCount"] != guests
    ):
        raise ToolFailureError("Invalid cartKey: create_cart again for this slot")
    _require_upi_choice(args, ctx)
    order = Order(
        new_id("do-ord-fx"),
        "dineout",
        "PENDING_PAYMENT",
        ctx.now,
        cart["amount"],
        restaurant_id=rest["id"],
        restaurant_name=rest["name"],
        payment_method="UPI",
    )
    ctx.world.orders[order.order_id] = order
    payment = Payment(new_id("paas-fx"), order.order_id, "dineout", planned=planned_outcome(ctx))
    ctx.world.payments[payment.paas_id] = payment
    return {
        "status": "PENDING_PAYMENT",
        "orderId": order.order_id,
        "paasId": payment.paas_id,
        "cartKey": args["cartKey"],
        "amount": cart["amount"],
        "pollingIntervalInMs": 5000,
        "maxTimeToPollForInMs": 300000,
        "bridgeUrl": f"{ctx.public_base}/_fake/pay/{payment.paas_id}",
    }


_BOOKING_STATUS = {
    "CONFIRMED": "confirmed",
    "PENDING_PAYMENT": "pending_payment",
    "PAYMENT_FAILED": "cancelled",
    "CANCELLED": "cancelled",
    "COMPLETED": "completed",
}


def get_booking_status(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    order = ctx.world.orders.get(args["orderId"])
    if order is None or order.server != ctx.server:
        raise ToolFailureError("Invalid orderId")
    return {"orderId": order.order_id, "status": _BOOKING_STATUS[order.status]}


def get_payment_options(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    from fake_mcp.domain.food import get_payment_options as shared  # noqa: PLC0415

    return shared(args, ctx)


HANDLERS: dict[str, Handler] = {
    "search_restaurants_dineout": search_restaurants_dineout,
    "get_restaurant_details": get_restaurant_details,
    "get_available_slots": get_available_slots,
    "create_cart": create_cart,
    "book_table": book_table,
    "get_booking_status": get_booking_status,
    "get_payment_options": get_payment_options,
}
