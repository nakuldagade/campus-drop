"""Cron commands, export, deletion and retention."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from core.models import ConfirmationToken, User
from drop.models import GroupRoom, Order, RoomStatus
from drop.services import account_hooks
from drop.tests.conftest import RESTAURANT, World

pytestmark = pytest.mark.django_db


def test_lock_due_rooms_locks_and_syncs(world: World) -> None:
    room = world.room_with_lines()
    type(world.drop).objects.filter(pk=world.drop.pk).update(
        cutoff_at=timezone.now() - timedelta(seconds=1)
    )
    call_command("lock_due_rooms", "--sync")
    assert GroupRoom.objects.get(invite_code=room["code"]).status == RoomStatus.SYNCED


def test_export_and_retention(world: World) -> None:
    state, out = world.placed()
    order_id = out["order_id"]
    world.host_api.http.put(
        f"/api/v1/orders/{order_id}/split/host-vpa",
        data={"vpa": "fixture@upi"},
        content_type="application/json",
        headers={"X-CSRFToken": world.host_api.csrf_token or ""},
    )
    export = world.host_api.get("/me/export")
    assert export.status_code == 200, export.content
    drop = export.json()["drop"]
    assert drop["host_vpas"] == [{"room_code": state["code"], "vpa": "fixture@upi"}]
    assert drop["orders"]
    assert drop["split_entries"]

    Order.objects.filter(pk=order_id).update(handed_over_at=timezone.now() - timedelta(days=2))
    ConfirmationToken.objects.update(
        created_at=timezone.now() - timedelta(days=3), expires_at=timezone.now() - timedelta(days=2)
    )
    counts = account_hooks.purge()
    assert counts["pickup_codes"] == 1
    assert counts["confirmation_tokens"] == 1
    assert counts["rooms"] == 0
    assert account_hooks.purge(timezone.now() + timedelta(days=20000))["rooms"] >= 1


def test_deleting_the_host_cancels_unplaced_rooms(world: World) -> None:
    room = world.synced_room()
    response = world.host_api.delete("/me")
    assert response.status_code == 204, response.content
    saved = GroupRoom.objects.get(invite_code=room["code"])
    assert saved.status == RoomStatus.CANCELLED
    assert saved.cancel_reason == "account_deleted"
    assert not User.objects.filter(pk=world.host.pk).exists()


def test_member_can_split_into_a_second_room(world: World) -> None:
    first = world.room_with_lines()
    response = world.member_api.post(
        "/rooms",
        {
            "drop_id": str(world.drop.pk),
            "restaurant_id": RESTAURANT,
            "address_id": "addr-fixture-campus-gate1",
            "replace_swiggy_cart_ack": True,
            "split_from_code": first["code"],
        },
        **{"Idempotency-Key": "split-1"},
    )
    # The member has no Swiggy connection: nothing moves.
    assert response.status_code == 409, response.content
    assert GroupRoom.objects.count() == 1
