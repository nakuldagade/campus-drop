"""UPI payment loop (ADR 0016) against the fake MCP."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone

from drop.models import GroupRoom, Order, PaymentState, RoomStatus
from drop.services.urls import allowed_url
from drop.tests.conftest import World

pytestmark = pytest.mark.django_db


def _upi(world: World, scenario: str | None = None) -> tuple[str, str]:
    if scenario:
        world.fake.state.arm("mcp", scenario, tool="place_food_order")
    state, out = world.placed("UPI")
    assert out["room_status"] == RoomStatus.PENDING_PAYMENT, out
    assert out["payment"]["state"] == "pending"
    return state["code"], out["order_id"]


def _poll(world: World, order_id: str) -> dict[str, Any]:
    Order.objects.filter(pk=order_id).update(
        last_payment_check_at=timezone.now() - timedelta(minutes=1)
    )
    response = world.host_api.get(f"/orders/{order_id}/payment-status")
    assert response.status_code == 200, response.content
    result: dict[str, Any] = response.json()
    return result


def _poll_until(world: World, order_id: str, wanted: str) -> dict[str, Any]:
    for _ in range(6):
        body = _poll(world, order_id)
        if body["room_status"] == wanted:
            return body
    raise AssertionError(f"never reached {wanted}: {body}")


def test_pending_then_paid(world: World) -> None:
    _, order_id = _upi(world)
    body = _poll_until(world, order_id, RoomStatus.PLACED)
    assert body["payment"]["state"] == PaymentState.PAID
    order = Order.objects.get(pk=order_id)
    assert (order.paas_id, order.echo_lat, order.bridge_url) == ("", "", "")
    assert order.pickup_code_ct is not None
    again = world.host_api.get(f"/orders/{order_id}/payment-status")
    assert again.status_code == 200
    assert world.member_api.get(f"/orders/{order_id}/payment-status").status_code == 403


def test_checks_are_throttled(world: World) -> None:
    _, order_id = _upi(world)
    before = world.fake.count("tool:check_payment_status")
    for _ in range(3):
        assert world.host_api.get(f"/orders/{order_id}/payment-status").status_code == 200
    assert world.fake.count("tool:check_payment_status") - before <= 1


@pytest.mark.parametrize(
    ("scenario", "status", "payment"),
    [
        ("upi_failed", RoomStatus.FAILED, PaymentState.FAILED),
        ("upi_refund_initiated", RoomStatus.CANCELLED, PaymentState.REFUND_INITIATED),
    ],
)
def test_terminal_failures_never_confirm(
    world: World, scenario: str, status: str, payment: str
) -> None:
    code, order_id = _upi(world, scenario)
    body = _poll_until(world, order_id, status)
    assert body["payment"]["state"] == payment
    assert world.fake.count("tool:confirm_order") == 0
    assert GroupRoom.objects.get(invite_code=code).status == status


def test_pending_forever_confirms_once_then_unresolved(world: World) -> None:
    _, order_id = _upi(world, "upi_pending_forever")
    Order.objects.filter(pk=order_id).update(
        payment_deadline_at=timezone.now() - timedelta(seconds=1)
    )
    for _ in range(3):
        body = _poll(world, order_id)
    assert body["payment"]["state"] == PaymentState.UNRESOLVED
    assert body["room_status"] == RoomStatus.PENDING_PAYMENT
    assert world.fake.count("tool:confirm_order") <= 1


def test_upi_unavailable_offers_cod_only(world: World) -> None:
    state = world.synced_room()
    world.fake.state.arm("mcp", "upi_unavailable", tool="get_payment_options")
    options = world.host_api.get(f"/rooms/{state['code']}/payment-options")
    assert options.status_code == 200, options.content
    assert options.json()["upi"] is False


def test_url_allowlist() -> None:
    assert allowed_url("https://pay.swiggy.com/x")
    assert allowed_url("http://pay.swiggy.com/x") is None
    assert allowed_url("https://evil.example/x") is None
    assert allowed_url("https://a:b@pay.swiggy.com/x") is None
    assert allowed_url(None) is None
