"""Dineout: confirm-gated FREE booking, one send, no blind retry (fake MCP)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from fest.models import DineoutBooking
from fest.tests.conftest import World, problem
from swiggy.tests.conftest import Fake

RESTAURANT = "do-fx-terrace"


def tomorrow() -> str:
    return (timezone.localdate() + timedelta(days=1)).isoformat()


def first_slot(world: World) -> dict[str, Any]:
    response = world.api.get(f"/dineout/{RESTAURANT}/slots?date={tomorrow()}")
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["powered_by_swiggy"] is True
    slot: dict[str, Any] = body["days"][0]["slots"][0]
    return slot


def confirm(world: World, slot: dict[str, Any], *, free: bool = True, **extra: Any) -> Any:
    deal = next(d for d in slot["deals"] if d["is_free"] is free)
    return world.api.post(
        "/dineout/confirmation",
        {
            "restaurant_id": RESTAURANT,
            "slot_id": slot["slot_id"],
            "item_id": deal["item_id"],
            "reservation_time": slot["reservation_time"],
            "guest_count": 2,
            **extra,
        },
    )


def book(world: World, draft: dict[str, Any], key: str = "b1", token: str | None = None) -> Any:
    return world.api.post(
        "/dineout/book",
        {
            "booking_ref": draft["booking_ref"],
            "confirmation_token": token or draft["confirmation_token"],
        },
        **{"Idempotency-Key": key},
    )


def sends(fake: Fake) -> int:
    return sum(o.server == "dineout" for w in fake.state.worlds.values() for o in w.orders.values())


def test_search_and_confirm_gate(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    found = world.api.get("/dineout/search?q=cafe").json()
    assert found["restaurants"][0]["id"] == RESTAURANT
    slot = first_slot(world)
    assert [d["bookable_here"] for d in slot["deals"]] == [True, False]
    assert problem(confirm(world, slot, free=False)) == "dineout-paid-deal-unsupported"
    assert problem(confirm(world, slot, slot_id="1")) == "dineout-slot-unavailable"
    draft = confirm(world, slot).json()
    assert draft["summary"]["price_paise"] == 0
    assert problem(book(world, draft, "bad", "cdt1.x.y")) == "confirmation-invalid"
    assert sends(fake) == 0

    first = book(world, draft)
    assert first.status_code == 201, first.content
    assert book(world, draft).json() == first.json()  # same key: replay
    assert problem(book(world, draft, "b2")) == "already-booked"
    assert problem(confirm(world, slot)) == "already-booked"
    assert sends(fake) == 1
    mine = world.api.get("/bookings/me").json()
    assert [b["status"] for b in mine["dineout"]] == ["confirmed"]


def test_ambiguous_with_order_id_is_looked_up(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    draft = confirm(world, first_slot(world)).json()
    fake.state.arm("mcp", "book_timeout_with_order_id", tool="book_table")
    response = book(world, draft)
    assert response.status_code == 201, response.content
    assert sends(fake) == 1


def test_ambiguous_without_order_id_is_never_resent(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    slot = first_slot(world)
    draft = confirm(world, slot).json()
    fake.state.arm("mcp", "book_timeout_no_order_id", tool="book_table")
    response = book(world, draft)
    assert response.status_code == 202, response.content
    assert response.json()["status"] == "unknown"
    assert problem(book(world, draft, "b2")) == "booking-in-progress"
    assert problem(confirm(world, slot)) == "booking-in-progress"
    assert sends(fake) == 1
    assert DineoutBooking.objects.get().send_count == 1
