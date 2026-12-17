"""Scenes: discovery, confirm-gated FREE and UPI booking, payment loop (fake MCP)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from fest.models import ScenesOrder
from fest.tests.conftest import World, problem
from swiggy.tests.conftest import Fake


def make_cart(world: World, event_id: str, ticket_id: str) -> dict[str, Any]:
    shown = world.api.get(f"/scenes/events/{event_id}")
    assert shown.status_code == 200, shown.content
    body = shown.json()
    show = body["shows"][0]
    response = world.api.post(
        "/scenes/cart",
        {
            "event_id": event_id,
            "venue_id": body["venue_id"],
            "show_id": show["show_id"],
            "ticket_id": ticket_id,
            "show_time": show["show_time"],
            "guest_count": 2,
        },
    )
    assert response.status_code == 201, response.content
    result: dict[str, Any] = response.json()
    return result


def confirm(world: World, cart: dict[str, Any], amount: int | None = None) -> Any:
    return world.api.post(
        "/scenes/confirmation",
        {
            "order_ref": cart["order_ref"],
            "expected_amount_paise": cart["amount_paise"] if amount is None else amount,
        },
    )


def place(world: World, cart: dict[str, Any], token: str, key: str = "s1") -> Any:
    return world.api.post(
        "/scenes/order",
        {"order_ref": cart["order_ref"], "confirmation_token": token},
        **{"Idempotency-Key": key},
    )


def poll(world: World, cart: dict[str, Any]) -> Any:
    ScenesOrder.objects.update(last_payment_check_at=timezone.now() - timedelta(seconds=40))
    return world.api.get(f"/scenes/orders/{cart['order_ref']}/payment-status")


def sends(fake: Fake) -> int:
    return sum(o.server == "scenes" for w in fake.state.worlds.values() for o in w.orders.values())


def test_nearby(swiggy_world: tuple[World, Fake]) -> None:
    world, _ = swiggy_world
    found = world.api.get("/scenes/nearby").json()
    assert found["source"] == "discover"
    assert found["collections"][0] == {"id": "genre-fx-music", "name": "Music"}
    assert world.api.get("/scenes/nearby?query=comedy").json()["events"][0]["id"] == "ev-fx-comedy"
    picked = world.api.get("/scenes/nearby?collection=genre-fx-free").json()
    assert [e["id"] for e in picked["events"]] == ["ev-fx-openmic"]


def test_free_booking(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    cart = make_cart(world, "ev-fx-openmic", "tkt-fx-free")
    assert (cart["checkout_mode"], cart["amount_paise"]) == ("FREE", 0)
    assert problem(place(world, cart, "cdt1.x.y", "bad")) == "confirmation-invalid"
    token = confirm(world, cart).json()["confirmation_token"]
    response = place(world, cart, token)
    assert response.status_code == 201, response.content
    assert response.json()["status"] == "confirmed"
    assert place(world, cart, token).json() == response.json()
    assert problem(place(world, cart, token, "s2")) == "already-booked"
    assert sends(fake) == 1
    assert ScenesOrder.objects.get().cart_key == ""


def test_upi_pending_then_paid(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    cart = make_cart(world, "ev-fx-indie", "tkt-fx-ga")
    assert (cart["checkout_mode"], cart["amount_paise"]) == ("UPI", 59800)
    assert cart["payment_options"] == {"upi": True}
    assert problem(confirm(world, cart, 100)) == "price-changed"
    token = confirm(world, cart).json()["confirmation_token"]
    response = place(world, cart, token)
    assert response.status_code == 202, response.content
    payment = response.json()["payment"]
    assert payment["state"] == "pending"
    assert payment["upi_qr_value"].startswith("upi://")
    assert payment["next_poll_after_ms"] >= 5000

    path = f"/scenes/orders/{cart['order_ref']}/payment-status"
    world.api.get(path)
    calls = fake.count("scenes:tools/call")
    world.api.get(path)  # within 5 s: no upstream call
    assert fake.count("scenes:tools/call") == calls
    for _ in range(3):
        last = poll(world, cart).json()
    assert (last["status"], last["payment"]["state"]) == ("confirmed", "paid")
    assert last["payment"]["upi_qr_value"] is None
    assert sends(fake) == 1


def test_upi_failed_and_unresolved(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    cart = make_cart(world, "ev-fx-indie", "tkt-fx-ga")
    place(world, cart, confirm(world, cart).json()["confirmation_token"])
    ScenesOrder.objects.update(payment_deadline_at=timezone.now() - timedelta(seconds=1))
    late = poll(world, cart).json()
    assert (late["status"], late["payment"]["state"]) == ("pending_payment", "unresolved")
    other = make_cart_blocked(world)
    assert problem(other) == "already-booked"
    fake.state.arm("mcp", "scenes_upi_failed", tool="check_payment_status")
    failed = poll(world, cart).json()
    assert (failed["status"], failed["payment"]["state"]) == ("failed", "failed")


def make_cart_blocked(world: World) -> Any:
    """A second cart for a show that is still awaiting payment."""
    body = world.api.get("/scenes/events/ev-fx-indie").json()
    show = body["shows"][0]
    return world.api.post(
        "/scenes/cart",
        {
            "event_id": "ev-fx-indie",
            "venue_id": body["venue_id"],
            "show_id": show["show_id"],
            "ticket_id": "tkt-fx-ga",
            "show_time": show["show_time"],
            "guest_count": 1,
        },
    )


def test_unavailable_is_not_bookable(swiggy_world: tuple[World, Fake]) -> None:
    world, _ = swiggy_world
    cart = make_cart(world, "ev-fx-indie", "tkt-fx-vip")
    assert cart["checkout_mode"] == "UNAVAILABLE"
    assert problem(confirm(world, cart)) == "scenes-checkout-unavailable"


def test_ambiguous_order_is_never_resent(swiggy_world: tuple[World, Fake]) -> None:
    world, fake = swiggy_world
    cart = make_cart(world, "ev-fx-openmic", "tkt-fx-free")
    token = confirm(world, cart).json()["confirmation_token"]
    fake.state.arm("mcp", "place_timeout_not_created", tool="place_event_order")
    response = place(world, cart, token)
    assert response.status_code == 202, response.content
    assert response.json()["status"] == "unknown"
    assert problem(place(world, cart, token, "s2")) == "booking-in-progress"
    assert world.api.get(f"/scenes/orders/{cart['order_ref']}").json()["status"] == "unknown"
    assert ScenesOrder.objects.get().send_count == 1
    assert sends(fake) == 0
