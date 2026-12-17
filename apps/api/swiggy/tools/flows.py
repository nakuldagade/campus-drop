"""Model-free building blocks for placement, payment and tracking (ADR 0006, 0012, 0016).

These helpers hold no state of their own. The caller (drop/services/placement.py, payment.py,
tracking.py) persists what they need on its order row (send_count, first_sent_at, paas_id,
payment_deadline_at, last_payment_check_at, confirm_order_called_at, last_tracked_at) and
passes the timestamps back in. Every helper is a pure decision function or one wrapper call,
so it can run inside a request or a worker step without sleeping for minutes.

Placement (ADR 0006/0012): `place_food_order` is "never" retried. After an ambiguous failure
(timeout, 5xx, broken transport) wait 2-5 s, call `get_food_orders`, adopt the order if exactly
one matches, resend once only if the lookup succeeded and found none, and otherwise stop and
report `ambiguous` (the human checks the Swiggy app). Definite failures (tool error such as a
minimum order, invalid arguments, auth, rate limit) are never followed by a lookup or resend.

Payment (ADR 0016): `check_payment_status` is instant on live, so we poll no faster than every
5 s (or `pollingIntervalInMs` if larger) for at most 5 minutes. `confirm_order` is called only
when the status asks for it, or once when the cap is reached with the payment still pending;
never on FAILED or REFUND-INITIATED.

Tracking: `track_food_order` at most once per 10 s per order (CLAUDE.md rule 4).
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal

import structlog

from swiggy.errors import (
    SwiggyClientError,
    SwiggyError,
    SwiggyRateLimited,
    SwiggyReauthRequired,
    SwiggyScopeError,
    SwiggyToolError,
    SwiggyUpstreamError,
)
from swiggy.tools import food
from swiggy.tools.payments import (
    ConfirmResult,
    PaymentHandles,
    PaymentState,
    PaymentStatus,
    check_payment_status,
    confirm_order,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from swiggy.client import SwiggyMcp

log = structlog.get_logger("swiggy.flows")

CHECK_DELAY_SECONDS = (2.0, 5.0)  # wait before the get_food_orders lookup (CLAUDE.md rule 3)
PLACED_AT_SKEW = timedelta(seconds=60)  # our clock vs Swiggy's when matching placedAt
MAX_SENDS = 2  # the first send plus one resend after a lookup that found nothing
PAYMENT_MIN_POLL_MS = 5_000
PAYMENT_WINDOW = timedelta(minutes=5)
TRACK_MIN_INTERVAL = timedelta(seconds=10)


# ---------------------------------------------------------------------------------- placement
def is_ambiguous_failure(exc: BaseException) -> bool:
    """True if the order may have been created upstream despite the error.

    A tool error, a validation failure, auth, scope and 429 mean Swiggy did not take the order.
    Timeouts and other upstream/transport failures (5xx, dropped stream) may hide a created one.
    """
    definite = (
        SwiggyToolError,
        SwiggyClientError,
        SwiggyReauthRequired,
        SwiggyScopeError,
        SwiggyRateLimited,
    )
    if isinstance(exc, definite):
        return False
    return isinstance(exc, SwiggyUpstreamError | OSError | TimeoutError)


@dataclass(frozen=True)
class PlacementAttempt:
    """What we sent, used to recognise the order in `get_food_orders`."""

    restaurant_id: str | None
    restaurant_name: str | None
    first_sent_at: datetime  # aware; when the first send started
    to_pay_paise: int | None = None
    known_order_ids: frozenset[str] = field(default_factory=frozenset)  # earlier orders


LookupOutcome = Literal["found", "absent", "ambiguous"]


@dataclass(frozen=True)
class LookupResult:
    outcome: LookupOutcome
    order: food.FoodOrder | None = None
    candidates: int = 0


def _matches(order: food.FoodOrder, attempt: PlacementAttempt) -> bool:
    if order.order_id in attempt.known_order_ids:
        return False
    same_place = (
        attempt.restaurant_id is not None and order.restaurant_id == attempt.restaurant_id
    ) or (
        attempt.restaurant_name is not None
        and order.restaurant_name is not None
        and order.restaurant_name.strip().casefold() == attempt.restaurant_name.strip().casefold()
    )
    if not same_place:
        return False
    placed = order.placed_at
    if placed is None or placed < attempt.first_sent_at - PLACED_AT_SKEW:
        return False
    return not (
        attempt.to_pay_paise is not None
        and order.total_paise is not None
        and order.total_paise != attempt.to_pay_paise
    )


def match_food_order(orders: food.FoodOrders, attempt: PlacementAttempt) -> LookupResult:
    """Pure: exactly one match is adopted; none is `absent`; several is `ambiguous`."""
    hits = [o for o in orders.orders if _matches(o, attempt)]
    if len(hits) == 1:
        return LookupResult("found", hits[0], 1)
    return LookupResult("absent" if not hits else "ambiguous", None, len(hits))


async def lookup_food_order(
    mcp: SwiggyMcp, *, address_id: str, attempt: PlacementAttempt
) -> LookupResult:
    """One `get_food_orders` call. A failed lookup is `ambiguous`, never `absent`."""
    try:
        orders = await food.get_food_orders(
            mcp, address_id=address_id, active_only=True, order_count=10
        )
    except SwiggyError as exc:
        log.warning("swiggy.placement_lookup_failed", error_class=type(exc).__name__)
        return LookupResult("ambiguous")
    return match_food_order(orders, attempt)


PlacementStatus = Literal["placed", "adopted", "ambiguous"]


@dataclass(frozen=True)
class PlacementOutcome:
    """`placed`: the send returned a result. `adopted`: the lookup found the order after an
    ambiguous failure (only `order` is set). `ambiguous`: stop and ask the human to check."""

    status: PlacementStatus
    sends: int
    result: food.PlaceResult | None = None
    order: food.FoodOrder | None = None


async def place_food_order_checked(
    mcp: SwiggyMcp,
    *,
    address_id: str,
    payment_method: Literal["Cash", "UPI"],
    attempt: PlacementAttempt,
    sends_so_far: int = 0,
    before_send: Callable[[int], Awaitable[None]] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: random.Random | None = None,
) -> PlacementOutcome:
    """Send `place_food_order` with check-then-retry. Never more than `MAX_SENDS` in total.

    `before_send(n)` runs before send number n (1-based) so the caller can persist the count
    first; if the process dies mid-call the next run starts with `sends_so_far=n` and goes
    straight to the lookup. Definite failures propagate unchanged.
    """
    pick = rng or random.Random()  # noqa: S311 (jitter, not crypto)
    sends = sends_so_far
    while True:
        if sends > 0:  # a previous send's fate is unknown: look before sending again
            await sleep(pick.uniform(*CHECK_DELAY_SECONDS))
            found = await lookup_food_order(mcp, address_id=address_id, attempt=attempt)
            if found.outcome == "found":
                return PlacementOutcome("adopted", sends, order=found.order)
            if found.outcome == "ambiguous" or sends >= MAX_SENDS:
                log.warning("swiggy.placement_ambiguous", sends=sends, lookup=found.outcome)
                return PlacementOutcome("ambiguous", sends)
        sends += 1
        if before_send is not None:
            await before_send(sends)
        try:
            result = await food.place_food_order(
                mcp,
                address_id=address_id,
                payment_method=payment_method,
                generate_upi_qr=True if payment_method == "UPI" else None,
            )
        except Exception as exc:
            if not is_ambiguous_failure(exc):
                raise
            log.warning("swiggy.placement_unknown", sends=sends, error_class=type(exc).__name__)
            continue
        return PlacementOutcome("placed", sends, result=result)


# ---------------------------------------------------------------------------------- payment
PaymentAction = Literal["wait", "paid", "failed", "refund_initiated", "cart_changed", "expired"]


@dataclass(frozen=True)
class PaymentStep:
    """One step of the payment loop.

    `wait`: still pending; call again no earlier than `next_check_at`. Terminal actions:
    `paid`, `failed`, `refund_initiated`, `cart_changed`, `expired` (cap reached and still not
    paid after the single confirm). `checked` is False when the step was throttled (no call).
    """

    action: PaymentAction
    next_check_at: datetime | None
    checked: bool
    confirm_called: bool = False
    status: PaymentStatus | None = None
    confirm: ConfirmResult | None = None


def payment_deadline(paid_flow_started_at: datetime) -> datetime:
    return paid_flow_started_at + PAYMENT_WINDOW


def _next_poll(now: datetime, status: PaymentStatus | None) -> datetime:
    interval = max(PAYMENT_MIN_POLL_MS, (status.polling_interval_ms if status else 0) or 0)
    return now + timedelta(milliseconds=interval)


_TERMINAL: dict[PaymentState, PaymentAction] = {
    "paid": "paid",
    "failed": "failed",
    "refund_initiated": "refund_initiated",
    "cancelled": "failed",
    "cart_changed": "cart_changed",
}


async def advance_payment(  # noqa: PLR0911
    mcp: SwiggyMcp,
    handles: PaymentHandles,
    *,
    now: datetime,
    deadline: datetime,
    last_checked_at: datetime | None,
    confirm_called: bool,
) -> PaymentStep:
    """Run at most one `check_payment_status` (and at most one `confirm_order`).

    Throttled: if the last check was under 5 s ago, nothing is called. The caller stores
    `last_checked_at=now` when `checked` and `confirm_called` when the step says so.
    """
    if last_checked_at is not None and now < last_checked_at + timedelta(
        milliseconds=PAYMENT_MIN_POLL_MS
    ):
        return PaymentStep(
            "wait", last_checked_at + timedelta(milliseconds=PAYMENT_MIN_POLL_MS), False
        )
    status = await check_payment_status(mcp, handles)
    state = status.state
    if state in _TERMINAL and not (state == "paid" and status.requires_confirmation):
        return PaymentStep(_TERMINAL[state], None, True, status=status)
    at_cap = now >= deadline
    wants_confirm = status.requires_confirmation or (at_cap and state in {"pending", "unknown"})
    if wants_confirm and not confirm_called:
        result = await confirm_order(mcp, handles)
        settled = result.confirmed is True or result.status.strip().upper() in {
            "SUCCESS",
            "CONFIRMED",
            "PAID",
        }
        if settled:
            return PaymentStep("paid", None, True, True, status, result)
        if at_cap:
            return PaymentStep("expired", None, True, True, status, result)
        return PaymentStep("wait", _next_poll(now, status), True, True, status, result)
    if at_cap:
        return PaymentStep("expired", None, True, status=status)
    return PaymentStep("wait", min(_next_poll(now, status), deadline), True, status=status)


# ---------------------------------------------------------------------------------- tracking
@dataclass(frozen=True)
class TrackStep:
    """`tracking` is None when throttled; show the cached copy until `next_track_at`."""

    tracking: food.Tracking | None
    next_track_at: datetime


def next_track_at(last_tracked_at: datetime | None, now: datetime) -> datetime:
    if last_tracked_at is None:
        return now
    return max(now, last_tracked_at + TRACK_MIN_INTERVAL)


async def track_if_due(
    mcp: SwiggyMcp, *, order_id: str, now: datetime, last_tracked_at: datetime | None
) -> TrackStep:
    """Call `track_food_order` only if 10 s have passed since the last call for this order.
    The caller stores `last_tracked_at=now` when `tracking` is not None (under a row lock, so
    two viewers of one order cannot both call)."""
    due = next_track_at(last_tracked_at, now)
    if due > now:
        return TrackStep(None, due)
    tracking = await food.track_food_order(mcp, order_id=order_id)
    return TrackStep(tracking, now + TRACK_MIN_INTERVAL)
