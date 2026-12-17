"""Regressions for the M1 review findings: proof of payment, cart safety, arrival words."""

from __future__ import annotations

import pytest

from drop.models import GroupRoom, Order, PlacementOutcome, RoomStatus
from drop.services import placement, rooms, tracking
from drop.tests.conftest import World
from swiggy.tools import food

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("status", ["UNKNOWN", "PAYMENT_INITIATED"])
def test_upi_without_proof_of_payment_is_never_placed(world: World, status: str) -> None:
    state = world.synced_room()
    assert world.confirm(state, "UPI").status_code == 201
    room = GroupRoom.objects.get(invite_code=state["code"])
    GroupRoom.objects.filter(pk=room.pk).update(status=RoomStatus.PLACING)
    order = Order.objects.create(
        room=room,
        drop_id=room.drop_id,
        seq=1,
        payment_method="UPI",
        pricing_snapshot=room.synced_snapshot,
        to_pay_paise=room.synced_to_pay_paise or 0,
        items_hash=room.synced_items_hash,
    )

    placement._accept(order, food.PlaceResult.model_validate({"status": status, "orderId": "o-1"}))

    room.refresh_from_db()
    assert room.status == RoomStatus.PENDING_PAYMENT
    assert Order.objects.get(pk=order.pk).payment_state != "paid"


def test_flush_is_skipped_when_another_room_holds_the_cart(world: World) -> None:
    state = world.synced_room()
    holder = GroupRoom.objects.get(invite_code=state["code"])
    stale = GroupRoom.objects.get(pk=holder.pk)
    assert rooms.holds_own_cart(stale)
    stale.status = RoomStatus.CART_CHANGED
    assert not rooms.holds_own_cart(stale)


def test_a_closed_attempt_cannot_send(world: World) -> None:
    state = world.synced_room()
    room = GroupRoom.objects.get(invite_code=state["code"])
    order = Order.objects.create(
        room=room,
        drop_id=room.drop_id,
        seq=1,
        payment_method="COD",
        pricing_snapshot=room.synced_snapshot,
        to_pay_paise=1,
        items_hash="h" * 64,
        placement_outcome=PlacementOutcome.REJECTED,
    )
    assert placement._mark_sending(order) is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("DELIVERED", RoomStatus.AT_POINT),
        ("Delivery partner reached restaurant", RoomStatus.TRACKING),
        ("UNDELIVERED", RoomStatus.TRACKING),
    ],
)
def test_only_exact_arrival_words_move_the_room_to_the_point(text: str, expected: str) -> None:
    assert tracking.target_status(RoomStatus.PLACED, text) == expected
