"""Dineout and Scenes wrappers end to end against the real fake server (MCP_MODE=fake).

Covers the live shapes (slots only in structuredContent, protobuf Money, string show ids, HTML
tnc), the FREE and UPI booking paths, the payment loop on these servers and the error scenarios.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from core.models import User
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyToolError, SwiggyUpstreamError
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, drive
from swiggy.tools import dineout as do
from swiggy.tools import ensure_tools
from swiggy.tools import flows as fl
from swiggy.tools import scenes as sc
from swiggy.tools.payments import PaymentHandles

pytestmark = pytest.mark.django_db

LAT, LNG = 19.1072, 72.8371
T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _mcp(user: User, scenarios: str | None = None) -> SwiggyMcp:
    headers = {"X-Fake-Scenario": scenarios} if scenarios else None
    return SwiggyMcp(user.pk, registry=ToolRegistry(), extra_headers=headers)


def _slot(mcp: SwiggyMcp, restaurant_id: str, *, free: bool) -> tuple[do.Slot, do.Deal]:
    date = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d")
    slots = drive(
        do.get_available_slots(
            mcp, restaurant_id=restaurant_id, date=date, latitude=LAT, longitude=LNG
        )
    )
    assert slots.slots, "slots come from structuredContent on live"
    for slot in slots.slots:
        for deal in slot.deals:
            if deal.is_free == free:
                return slot, deal
    raise AssertionError("no matching deal")


# ---------------------------------------------------------------------------------- dineout
def test_dineout_search_and_details(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    drive(ensure_tools(mcp, do.SERVER, do.BOOKING_FLOW_TOOLS))
    found = drive(do.search_restaurants_dineout(mcp, query="fixture", latitude=LAT, longitude=LNG))
    terrace = next(r for r in found.restaurants if r.id == "do-fx-terrace")
    assert terrace.rating_text is not None
    assert terrace.cost_for_two_text is not None
    assert terrace.distance_text is not None
    details = drive(
        do.get_restaurant_details(mcp, restaurant_id="do-fx-terrace", latitude=LAT, longitude=LNG)
    )
    assert details.name == terrace.name


def test_dineout_free_deal_books_in_one_step(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    slot, deal = _slot(mcp, "do-fx-terrace", free=True)
    booked = drive(
        do.book_table(
            mcp,
            restaurant_id="do-fx-terrace",
            slot_id=deal.slot_id,
            item_id=deal.item_id,
            reservation_time=slot.reservation_time,
            guest_count=2,
            latitude=LAT,
            longitude=LNG,
        )
    )
    assert booked.outcome == "confirmed"
    assert booked.order_id is not None
    status = drive(do.get_booking_status(mcp, order_id=booked.order_id))
    assert status.state == "confirmed"


def test_dineout_processing_is_resolved_by_status_lookup(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user, "book_timeout_with_order_id")
    slot, deal = _slot(mcp, "do-fx-terrace", free=True)
    booked = drive(
        do.book_table(
            mcp,
            restaurant_id="do-fx-terrace",
            slot_id=deal.slot_id,
            item_id=deal.item_id,
            reservation_time=slot.reservation_time,
            guest_count=2,
            latitude=LAT,
            longitude=LNG,
        )
    )
    assert booked.outcome == "unknown"
    assert booked.order_id is not None
    assert drive(do.get_booking_status(mcp, order_id=booked.order_id)).state == "confirmed"


def test_dineout_timeout_without_order_id_is_never_resent(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    slot, deal = _slot(mcp, "do-fx-terrace", free=True)
    fake.state.arm("mcp", "book_timeout_no_order_id", tool="book_table")
    before = fake.count("dineout:tools/call")
    with pytest.raises(SwiggyUpstreamError):
        drive(
            do.book_table(
                mcp,
                restaurant_id="do-fx-terrace",
                slot_id=deal.slot_id,
                item_id=deal.item_id,
                reservation_time=slot.reservation_time,
                guest_count=2,
                latitude=LAT,
                longitude=LNG,
            )
        )
    assert fake.count("dineout:tools/call") == before + 1  # "never" class: one attempt


def test_dineout_paid_deal_upi_loop(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    slot, deal = _slot(mcp, "do-fx-rooftop", free=False)
    assert deal.booking_price_paise is not None
    args = {
        "restaurant_id": "do-fx-rooftop",
        "slot_id": deal.slot_id,
        "item_id": deal.item_id,
        "reservation_time": slot.reservation_time,
        "guest_count": 2,
        "latitude": LAT,
        "longitude": LNG,
    }
    cart = drive(do.create_cart(mcp, **args))  # type: ignore[arg-type]
    assert cart.amount_paise == deal.booking_price_paise * 2
    opts = drive(do.get_payment_options(mcp))
    assert opts.place_order_tool_name is not None or opts.all_methods is not None
    with pytest.raises(SwiggyToolError):  # paid deal without its cart is rejected
        drive(do.book_table(mcp, **args))  # type: ignore[arg-type]
    booked = drive(do.book_table(mcp, cart_key=cart.cart_key, generate_upi_qr=True, **args))  # type: ignore[arg-type]
    assert booked.outcome == "pending_payment"
    assert booked.paas_id and booked.order_id
    handles = PaymentHandles("dineout", booked.paas_id, booked.order_id)
    now, step = T0, None
    for _ in range(5):
        step = drive(
            fl.advance_payment(
                mcp,
                handles,
                now=now,
                deadline=fl.payment_deadline(T0),
                last_checked_at=None,
                confirm_called=False,
            )
        )
        if step.action != "wait":
            break
        now += timedelta(seconds=5)
    assert step is not None
    assert step.action == "paid"
    assert drive(do.get_booking_status(mcp, order_id=booked.order_id)).state == "confirmed"


# ---------------------------------------------------------------------------------- scenes
def _show(mcp: SwiggyMcp, event_id: str) -> sc.Show:
    listing = drive(sc.list_event_shows(mcp, event_id=event_id, latitude=LAT, longitude=LNG))
    shows = listing.shows
    assert shows
    assert all(s.on_sale for s in shows)
    return shows[0]


def test_scenes_discovery_shapes(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    found = drive(sc.discover_events(mcp, latitude=LAT, longitude=LNG))
    assert {e.event_id for e in found.events} >= {"ev-fx-indie", "ev-fx-openmic"}
    assert all(e.price_text for e in found.events)
    show = _show(mcp, "ev-fx-indie")
    assert isinstance(show.show_id, int)
    assert show.venue_id == "ven-fx-hall"
    general = next(t for t in show.tickets if t.id == "tkt-fx-ga")
    assert general.price_paise == 29_900
    assert general.available
    assert general.tnc_text == "Fixture terms: entry 30 minutes before the show."
    assert not next(t for t in show.tickets if t.id == "tkt-fx-vip").available


def test_scenes_free_ticket_needs_the_echo(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    show = _show(mcp, "ev-fx-openmic")
    cart = drive(
        sc.create_event_cart(
            mcp,
            venue_id="ven-fx-cafe",
            show=show,
            ticket_id="tkt-fx-free",
            guest_count=1,
            latitude=LAT,
            longitude=LNG,
        )
    )
    assert cart.checkout_mode == "FREE"
    assert cart.total_amount is not None
    assert cart.total_amount.paise == 0
    with pytest.raises(SwiggyToolError):
        drive(sc.place_event_order(mcp, cart_key=cart.cart_key, payment_method="FREE"))
    echo = {
        "venueId": "ven-fx-cafe",
        "showId": show.show_id,
        "ticketId": "tkt-fx-free",
        "showTime": show.show_time_unix,
        "guestCount": 1,
        "latitude": LAT,
        "longitude": LNG,
    }
    placed = drive(
        sc.place_event_order(mcp, cart_key=cart.cart_key, payment_method="FREE", free_echo=echo)
    )
    assert (placed.status, placed.pending_payment) == ("CONFIRMED", False)
    assert placed.order_id is not None
    assert drive(sc.get_event_booking_status(mcp, order_id=placed.order_id)).state == "confirmed"


@pytest.mark.parametrize(
    ("scenario", "action", "booking"),
    [(None, "paid", "confirmed"), ("scenes_upi_failed", "failed", "failed")],
)
def test_scenes_upi_ticket(
    fake: Fake, connected_user: User, scenario: str | None, action: str, booking: str
) -> None:
    mcp = _mcp(connected_user, scenario)
    show = _show(mcp, "ev-fx-indie")
    cart = drive(
        sc.create_event_cart(
            mcp,
            venue_id="ven-fx-hall",
            show=show,
            ticket_id="tkt-fx-ga",
            guest_count=2,
            latitude=LAT,
            longitude=LNG,
        )
    )
    assert cart.checkout_mode == "UPI"
    assert cart.total_amount is not None
    assert cart.total_amount.paise == 59_800
    drive(sc.get_payment_options(mcp, cart_key=cart.cart_key))
    placed = drive(
        sc.place_event_order(
            mcp, cart_key=cart.cart_key, payment_method="UPI", generate_upi_qr=True
        )
    )
    assert placed.pending_payment
    assert placed.paas_id and placed.order_id
    handles = PaymentHandles("scenes", placed.paas_id, placed.order_id)
    now, step = T0, None
    for _ in range(5):
        step = drive(
            fl.advance_payment(
                mcp,
                handles,
                now=now,
                deadline=fl.payment_deadline(T0),
                last_checked_at=None,
                confirm_called=False,
            )
        )
        if step.action != "wait":
            break
        now += timedelta(seconds=5)
    assert step is not None
    assert (step.action, step.confirm_called) == (action, False)
    assert drive(sc.get_event_booking_status(mcp, order_id=placed.order_id)).state == booking
