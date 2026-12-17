"""Placement safety (ADR 0012) against the fake MCP fault scenarios."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.core.management import call_command
from django.utils import timezone

from drop.models import GroupRoom, Order, PlacementOutcome, RoomStatus
from drop.services import placement
from drop.tests.conftest import World
from swiggy.tools import flows, food

pytestmark = pytest.mark.django_db


def _ready(world: World) -> tuple[str, str]:
    state = world.synced_room()
    response = world.confirm(state)
    assert response.status_code == 201, response.content
    return state["code"], response.json()["confirmation_token"]


def _status(code: str) -> str:
    return GroupRoom.objects.get(invite_code=code).status


def _calls(world: World) -> int:
    return world.fake.count("tool:place_food_order")


def test_timeout_after_creation_adopts_without_resending(
    world: World, placement_sleeps: list[float]
) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "place_timeout_created", tool="place_food_order")
    response = world.place(code, token)
    assert response.status_code == 201, response.content
    order = Order.objects.get(pk=response.json()["order_id"])
    assert order.placement_outcome == PlacementOutcome.ADOPTED
    assert order.send_count == 1
    assert 2.0 <= placement_sleeps[0] <= 5.0


def test_timeout_without_creation_resends_once(world: World) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "place_timeout_not_created", tool="place_food_order")
    response = world.place(code, token)
    assert response.status_code == 201, response.content
    assert Order.objects.get(pk=response.json()["order_id"]).send_count == 2


def test_two_ambiguous_sends_stay_checking_then_fail_at_deadline(world: World) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "place_timeout_not_created", times=2, tool="place_food_order")
    response = world.place(code, token)
    assert response.status_code == 202, response.content
    assert _status(code) == RoomStatus.PLACING
    order_id = response.json()["order_id"]
    again = world.place(code, token, key="place-2")
    assert again.status_code == 409, again.content
    assert Order.objects.get(pk=order_id).send_count == 2

    view = world.host_api.get(f"/orders/{order_id}")
    assert view.json()["checking"] is True
    Order.objects.filter(pk=order_id).update(reconcile_until=timezone.now() - timedelta(seconds=1))
    call_command("reconcile_placements")
    assert _status(code) == RoomStatus.FAILED
    assert Order.objects.get(pk=order_id).send_count == 2


def test_lookup_failure_never_resends(world: World) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "place_timeout_created", tool="place_food_order")
    world.fake.state.arm("mcp", "place_lookup_fails", times=10, tool="get_food_orders")
    response = world.place(code, token)
    assert response.status_code == 202, response.content
    order_id = response.json()["order_id"]
    assert Order.objects.get(pk=order_id).send_count == 1
    world.fake.state.armed.clear()
    call_command("reconcile_placements")
    assert _status(code) == RoomStatus.PLACED


def test_upstream_rejection_fails_without_retry(world: World) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "place_rejected_min_order", tool="place_food_order")
    response = world.place(code, token)
    assert response.status_code >= 400, response.content
    assert _status(code) == RoomStatus.FAILED
    assert Order.objects.get(room__invite_code=code).send_count == 1


def test_changed_cart_is_not_placed(world: World) -> None:
    code, token = _ready(world)
    world.fake.state.arm("mcp", "cart_changed", times=5, tool="get_food_cart")
    response = world.place(code, token)
    assert response.status_code == 409, response.content
    assert _status(code) == RoomStatus.CART_CHANGED
    assert Order.objects.get(room__invite_code=code).send_count == 0


def test_bad_token_and_non_host(world: World) -> None:
    code, token = _ready(world)
    wrong = world.place(code, "x" * len(token))
    assert wrong.status_code in {409, 422}, wrong.content
    denied = world.member_api.post(
        f"/rooms/{code}/place", {"confirmation_token": token}, **{"Idempotency-Key": "m-1"}
    )
    assert denied.status_code == 403, denied.content
    assert _status(code) == RoomStatus.AWAITING_CONFIRM
    assert not Order.objects.exists()


def test_reconcile_returns_unsent_attempt_to_synced(world: World) -> None:
    code, token = _ready(world)
    room, order = placement._begin(world.host, code, token)
    Order.objects.filter(pk=order.pk).update(updated_at=timezone.now() - timedelta(minutes=5))
    call_command("reconcile_placements")
    assert _status(code) == RoomStatus.SYNCED
    assert room.pk


def _found(**extra: Any) -> food.FoodOrder:
    data: dict[str, Any] = {
        "orderId": "o-1",
        "restaurantId": "r",
        "orderTotal": 100,
        "orderTime": int(timezone.now().timestamp() * 1000),
        **extra,
    }
    return food.FoodOrder.model_validate(data)


def test_match_rule() -> None:
    attempt = flows.PlacementAttempt("r", "R", timezone.now(), 10000, frozenset({"old"}))

    def outcome(*orders: food.FoodOrder) -> str:
        found = food.FoodOrders.model_construct(orders=list(orders))
        return placement.match_orders(found, attempt).outcome

    assert outcome() == "absent"
    assert outcome(_found(orderId="old")) == "absent"
    assert outcome(_found(restaurantId="other")) == "absent"
    # No restaurant or no time: cannot say it is absent, so never re-send.
    assert outcome(food.FoodOrder.model_validate({"orderId": "o-2"})) == "ambiguous"
