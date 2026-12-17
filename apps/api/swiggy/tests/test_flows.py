"""swiggy.tools.flows: check-then-retry placement, the payment step and the tracking throttle.

Pure decision tests first, then integration tests against the real fake server (MCP_MODE=fake)
covering the placement, payment and tracking scenarios.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from core.models import User
from swiggy.client import SwiggyMcp
from swiggy.errors import (
    SwiggyAuthExpired,
    SwiggyClientError,
    SwiggyRateLimited,
    SwiggyScopeError,
    SwiggyTimeout,
    SwiggyToolError,
    SwiggyUpstreamError,
)
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, drive
from swiggy.tools import flows as fl
from swiggy.tools import food
from swiggy.tools.payments import PaymentHandles

CAMPUS = "addr-fixture-campus-gate1"
BIRYANI = "rest-fx-biryani"
T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _order(**kw: Any) -> food.FoodOrder:
    base: dict[str, Any] = {
        "orderId": "o1",
        "restaurantId": BIRYANI,
        "restaurantName": "Fixture Biryani House",
        "orderTotal": 250,
        "placedAt": int(T0.timestamp()),
    }
    return food.FoodOrder.model_validate({**base, **kw})


def _attempt(**kw: Any) -> fl.PlacementAttempt:
    base: dict[str, Any] = {
        "restaurant_id": BIRYANI,
        "restaurant_name": "Fixture Biryani House",
        "first_sent_at": T0,
        "to_pay_paise": 25_000,
    }
    return fl.PlacementAttempt(**{**base, **kw})


# ---------------------------------------------------------------------------------- pure
def test_ambiguous_failure_classes() -> None:
    assert fl.is_ambiguous_failure(SwiggyTimeout())
    assert fl.is_ambiguous_failure(SwiggyUpstreamError())
    assert fl.is_ambiguous_failure(TimeoutError())
    for definite in (
        SwiggyToolError("Minimum order value not met"),
        SwiggyClientError(),
        SwiggyAuthExpired(),
        SwiggyScopeError(),
        SwiggyRateLimited(),
        ValueError("bug"),
    ):
        assert not fl.is_ambiguous_failure(definite), definite


def test_match_adopts_exactly_one() -> None:
    orders = food.FoodOrders(orders=[_order()])
    found = fl.match_food_order(orders, _attempt())
    assert (found.outcome, found.order and found.order.order_id) == ("found", "o1")


@pytest.mark.parametrize(
    ("order_kw", "attempt_kw"),
    [
        ({"restaurantId": "other", "restaurantName": "Other"}, {}),
        ({"placedAt": int((T0 - timedelta(minutes=5)).timestamp())}, {}),  # too old
        ({"orderTotal": 999}, {}),  # different total
        ({}, {"known_order_ids": frozenset({"o1"})}),  # an earlier order of ours
        ({"placedAt": None}, {}),
    ],
)
def test_match_rejects(order_kw: dict[str, Any], attempt_kw: dict[str, Any]) -> None:
    orders = food.FoodOrders(orders=[_order(**order_kw)])
    assert fl.match_food_order(orders, _attempt(**attempt_kw)).outcome == "absent"


def test_match_by_name_skew_and_missing_total() -> None:
    within_skew = _order(restaurantId=None, placedAt=int((T0 - timedelta(seconds=30)).timestamp()))
    no_total = _order(orderId="o2", orderTotal=None)
    assert fl.match_food_order(food.FoodOrders(orders=[within_skew]), _attempt()).outcome == "found"
    both = fl.match_food_order(food.FoodOrders(orders=[within_skew, no_total]), _attempt())
    assert (both.outcome, both.candidates) == ("ambiguous", 2)


def test_track_due_times() -> None:
    assert fl.next_track_at(None, T0) == T0
    assert fl.next_track_at(T0, T0 + timedelta(seconds=3)) == T0 + timedelta(seconds=10)
    assert fl.next_track_at(T0, T0 + timedelta(seconds=11)) == T0 + timedelta(seconds=11)
    assert fl.payment_deadline(T0) == T0 + timedelta(minutes=5)


# ---------------------------------------------------------------------------------- integration
pytestmark_db = pytest.mark.django_db


def _mcp(user: User, scenarios: str | None = None) -> SwiggyMcp:
    headers = {"X-Fake-Scenario": scenarios} if scenarios else None
    return SwiggyMcp(user.pk, registry=ToolRegistry(), extra_headers=headers)


def _fill(mcp: SwiggyMcp) -> food.Cart:
    return drive(
        food.sync_cart(
            mcp,
            restaurant_id=BIRYANI,
            address_id=CAMPUS,
            lines=[food.CartLineIn("item-fx-veg-biryani", 1)],
        )
    )


class Sleeps:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def _place(
    mcp: SwiggyMcp, cart: food.Cart, method: str = "Cash", **kw: Any
) -> tuple[fl.PlacementOutcome, Sleeps, list[int]]:
    sleeps, sends = Sleeps(), []

    async def before_send(n: int) -> None:
        sends.append(n)

    attempt = fl.PlacementAttempt(
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant_name,
        first_sent_at=datetime.now(UTC),
        to_pay_paise=cart.to_pay_paise,
    )
    outcome = drive(
        fl.place_food_order_checked(
            mcp,
            address_id=CAMPUS,
            payment_method=method,  # type: ignore[arg-type]
            attempt=attempt,
            before_send=before_send,
            sleep=sleeps,
            rng=random.Random(7),
            **kw,
        )
    )
    return outcome, sleeps, sends


def _order_count(mcp: SwiggyMcp) -> int:
    return len(drive(food.get_food_orders(mcp, address_id=CAMPUS, order_count=15)).orders)


@pytestmark_db
def test_cod_places_once(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    outcome, sleeps, sends = _place(mcp, _fill(mcp))
    assert (outcome.status, outcome.sends, sends, sleeps.calls) == ("placed", 1, [1], [])
    assert outcome.result is not None
    assert not outcome.result.pending_payment
    assert _order_count(mcp) == 1


@pytestmark_db
def test_timeout_after_create_is_adopted_not_resent(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    fake.state.arm("mcp", "place_timeout_created", tool="place_food_order")
    outcome, sleeps, sends = _place(mcp, cart)
    assert (outcome.status, outcome.sends, sends) == ("adopted", 1, [1])
    assert outcome.order is not None
    assert len(sleeps.calls) == 1
    assert 2.0 <= sleeps.calls[0] <= 5.0
    assert _order_count(mcp) == 1  # never a duplicate


@pytestmark_db
def test_timeout_without_create_resends_once(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    fake.state.arm("mcp", "place_timeout_not_created", tool="place_food_order")
    outcome, _, sends = _place(mcp, cart)
    assert (outcome.status, outcome.sends, sends) == ("placed", 2, [1, 2])
    assert _order_count(mcp) == 1


@pytestmark_db
def test_two_unknown_sends_stop_as_ambiguous(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    fake.state.arm("mcp", "place_timeout_not_created", tool="place_food_order", times=2)
    outcome, sleeps, sends = _place(mcp, cart)
    assert (outcome.status, outcome.sends, sends) == ("ambiguous", 2, [1, 2])
    assert len(sleeps.calls) == 2  # looked before the resend and after it
    assert _order_count(mcp) == 0


@pytestmark_db
def test_failed_lookup_is_ambiguous_and_never_resends(
    fake: Fake, connected_user: User, no_sleep: list[float]
) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    fake.state.arm("mcp", "place_timeout_not_created", tool="place_food_order")
    fake.state.arm("mcp", "place_lookup_fails", tool="get_food_orders", times=10)
    outcome, _, sends = _place(mcp, cart)
    assert (outcome.status, outcome.sends, sends) == ("ambiguous", 1, [1])


@pytestmark_db
def test_definite_rejection_propagates_without_lookup(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    fake.state.arm("mcp", "place_rejected_min_order", tool="place_food_order")
    before = fake.count("food:tools/call")
    with pytest.raises(SwiggyToolError) as info:
        _place(mcp, cart)
    assert info.value.reason == "min_order"
    assert fake.count("food:tools/call") == before + 1  # no lookup, no resend


@pytestmark_db
def test_resume_after_crash_looks_first(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    cart = _fill(mcp)
    first, _, _ = _place(mcp, cart)
    assert first.status == "placed"
    outcome, _, sends = _place(mcp, _fill(mcp), sends_so_far=1)
    assert (outcome.status, sends) == ("adopted", [])  # the earlier order matches: no send


# ---------------------------------------------------------------------------------- payment
def _upi(mcp: SwiggyMcp) -> PaymentHandles:
    outcome, _, _ = _place(mcp, _fill(mcp), method="UPI")
    result = outcome.result
    assert result is not None
    assert result.pending_payment
    assert result.paas_id and result.order_id
    return PaymentHandles(
        "food",
        result.paas_id,
        result.order_id,
        CAMPUS,
        result.cart_id,
        result.echo_lat,
        result.echo_lng,
    )


def _step(
    mcp: SwiggyMcp,
    handles: PaymentHandles,
    now: datetime,
    last: datetime | None = None,
    confirmed: bool = False,
) -> fl.PaymentStep:
    return drive(
        fl.advance_payment(
            mcp,
            handles,
            now=now,
            deadline=fl.payment_deadline(T0),
            last_checked_at=last,
            confirm_called=confirmed,
        )
    )


@pytestmark_db
def test_upi_pending_then_paid_with_throttle(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    handles = _upi(mcp)
    first = _step(mcp, handles, T0)
    assert (first.action, first.checked) == ("wait", True)
    assert first.next_check_at == T0 + timedelta(seconds=5)
    calls = fake.count("food:tools/call")
    throttled = _step(mcp, handles, T0 + timedelta(seconds=2), last=T0)
    assert (throttled.action, throttled.checked) == ("wait", False)
    assert throttled.next_check_at == T0 + timedelta(seconds=5)
    assert fake.count("food:tools/call") == calls  # nothing sent inside 5 s
    now = T0
    for _ in range(5):
        now += timedelta(seconds=5)
        step = _step(mcp, handles, now, last=now - timedelta(seconds=5))
        if step.action != "wait":
            break
    assert (step.action, step.confirm_called) == ("paid", False)


@pytestmark_db
@pytest.mark.parametrize(
    ("scenario", "action"),
    [
        ("upi_failed", "failed"),
        ("upi_refund_initiated", "refund_initiated"),
        ("cart_changed", "cart_changed"),
    ],
)
def test_upi_terminal_failures_never_confirm(
    fake: Fake, connected_user: User, scenario: str, action: str
) -> None:
    handles = _upi(_mcp(connected_user))
    mcp = _mcp(connected_user, scenario)
    step = _step(mcp, handles, T0)
    assert (step.action, step.confirm_called) == (action, False)
    at_cap = _step(mcp, handles, T0 + timedelta(minutes=6), last=T0)
    assert (at_cap.action, at_cap.confirm_called) == (action, False)


@pytestmark_db
def test_upi_requires_confirmation_confirms_once(fake: Fake, connected_user: User) -> None:
    handles = _upi(_mcp(connected_user))
    mcp = _mcp(connected_user, "upi_requires_confirmation")
    now, step = T0, _step(mcp, handles, T0)
    while step.action == "wait" and not step.confirm_called:
        now += timedelta(seconds=5)
        step = _step(mcp, handles, now, last=now - timedelta(seconds=5))
    assert (step.action, step.confirm_called) == ("paid", True)
    assert step.confirm is not None
    assert step.confirm.confirmed is True


@pytestmark_db
def test_upi_stuck_confirms_once_at_cap_then_expires(fake: Fake, connected_user: User) -> None:
    handles = _upi(_mcp(connected_user))
    mcp = _mcp(connected_user, "upi_pending_forever")
    before_cap = _step(mcp, handles, T0 + timedelta(minutes=4, seconds=58))
    assert before_cap.action == "wait"
    assert before_cap.next_check_at == fl.payment_deadline(T0)  # never sleeps past the cap
    at_cap = _step(mcp, handles, T0 + timedelta(minutes=5))
    assert (at_cap.action, at_cap.confirm_called) == ("expired", True)
    again = _step(mcp, handles, T0 + timedelta(minutes=6), confirmed=True)
    assert (again.action, again.confirm_called) == ("expired", False)  # at most one confirm


# ---------------------------------------------------------------------------------- tracking
@pytestmark_db
def test_tracking_is_throttled_to_ten_seconds(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    outcome, _, _ = _place(mcp, _fill(mcp))
    assert outcome.result is not None
    order_id = outcome.result.order_id
    assert order_id is not None
    first = drive(fl.track_if_due(mcp, order_id=order_id, now=T0, last_tracked_at=None))
    assert first.tracking is not None
    assert first.tracking.orders
    calls = fake.count("food:tools/call")
    soon = drive(
        fl.track_if_due(mcp, order_id=order_id, now=T0 + timedelta(seconds=9), last_tracked_at=T0)
    )
    assert (soon.tracking, soon.next_track_at) == (None, T0 + timedelta(seconds=10))
    assert fake.count("food:tools/call") == calls
    later = drive(
        fl.track_if_due(mcp, order_id=order_id, now=T0 + timedelta(seconds=10), last_tracked_at=T0)
    )
    assert later.tracking is not None
    assert later.next_track_at == T0 + timedelta(seconds=20)
