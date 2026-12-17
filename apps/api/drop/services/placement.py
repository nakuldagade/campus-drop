"""POST rooms/{code}/place: placement safety (ADR 0012).

Order of events: (A) one transaction verifies and consumes the token, moves to PLACING and writes
the attempt; (B) the cart is re-read and compared; (C) `place_food_order` is sent once. An
ambiguous outcome is checked with `get_food_orders` before at most ONE re-send; anything still
unknown stays PLACING and is reconciled by lookup only. Nothing is ever blindly retried.
"""

from __future__ import annotations

import asyncio
import random
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import ConfirmationPurpose
from core.services import confirmation
from drop.errors import (
    CHECKING_COPY,
    AlreadyPlaced,
    CartChanged,
    HostOnly,
    PlacementInProgress,
    RoomStateConflict,
)
from drop.models import (
    GroupRoom,
    Order,
    PaymentMethod,
    PaymentState,
    PlacementOutcome,
    RoomStatus,
)
from drop.services import confirmation_food, rooms, snapshot, state, views
from drop.services.payment_out import payment_out
from drop.services.placed import mark_placed
from drop.services.urls import allowed_url
from swiggy.errors import (
    SwiggyError,
    SwiggyOrderUnconfirmed,
    SwiggyReauthRequired,
    SwiggySessionRevoked,
    SwiggyToolError,
)
from swiggy.tools import flows

if TYPE_CHECKING:
    from uuid import UUID

    from core.errors import DomainError
    from core.models import User
    from drop.gateway import FoodGateway, PlaceMethod
    from swiggy.tools import food

logger = structlog.get_logger(__name__)

REJECTED_STATUSES = frozenset({"FAILED", "REJECTED", "CANCELLED"})
# Only these prove Swiggy has the order. A UPI order in any other state is never shown as placed.
CONFIRMED_STATUSES = frozenset(
    {
        "PLACED",
        "CONFIRMED",
        "SUCCESS",
        "ACCEPTED",
        "PREPARING",
        "PICKED_UP",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    }
)
STALE_SENDING = timedelta(seconds=60)
LOOKUP_EVERY = timedelta(seconds=10)
UNCONFIRMED_COPY = "Unconfirmed: check the Swiggy app before trying again."
PLACED_COPY = "Order placed with Swiggy."
PAY_COPY = "Complete the payment to place your order."

sleep = asyncio.sleep  # tests replace this module attribute


def retry_delay() -> float:
    return random.uniform(*flows.CHECK_DELAY_SECONDS)  # noqa: S311 - jitter, not a secret


# ------------------------------------------------------------------------------ (A) begin
def _status_conflict(room: GroupRoom) -> DomainError:
    order = views.current_order(room)
    extra: dict[str, Any] = {"order_id": str(order.pk) if order else None}
    if room.status == RoomStatus.PLACING:
        return PlacementInProgress(extra=extra)
    if room.status == RoomStatus.PENDING_PAYMENT or room.status in state.PLACED_OR_LATER:
        return AlreadyPlaced(extra=extra)
    return RoomStateConflict(extra={"current_status": room.status, "version": room.version})


def _begin(user: User, code: str, token: str) -> tuple[GroupRoom, Order]:
    room = views.load_room(user, code)
    if not views.require_member(room, user).is_host:
        raise HostOnly()
    if room.status != RoomStatus.AWAITING_CONFIRM:
        raise _status_conflict(room)
    created: list[Order] = []

    def mutate(locked: GroupRoom) -> None:
        confirmation.verify_and_consume(
            token,
            ConfirmationPurpose.FOOD_PLACE,
            locked.pk,
            user,
            confirmation_food.binding_for(locked, version=locked.version - 1),
        )
        last = Order.objects.filter(room=locked).order_by("-seq").first()
        Order.objects.filter(room=locked, is_current=True).update(
            is_current=False, placement_outcome=PlacementOutcome.SUPERSEDED
        )
        created.append(
            Order.objects.create(
                room=locked,
                drop_id=locked.drop_id,
                seq=(last.seq if last else 0) + 1,
                payment_method=locked.payment_method,
                pricing_snapshot=locked.synced_snapshot,
                to_pay_paise=locked.synced_to_pay_paise or 0,
                items_hash=locked.synced_items_hash,
                reconcile_until=timezone.now()
                + timedelta(seconds=settings.PLACEMENT_RECONCILE_WINDOW_SECONDS),
            )
        )

    try:
        room = state.transition(
            room.pk,
            to=RoomStatus.PLACING,
            expected_from={RoomStatus.AWAITING_CONFIRM},
            actor="host",
            mutate=mutate,
        )
    except RoomStateConflict:
        raise _status_conflict(GroupRoom.objects.get(pk=room.pk)) from None
    return room, created[0]


# ------------------------------------------------------------------------------ transitions
def _close(order: Order, to: str, outcome: str, status_text: str = "") -> None:
    """End a PLACING attempt without an order."""

    def mutate(_: GroupRoom) -> None:
        order.placement_outcome = outcome
        order.swiggy_status_text = status_text
        order.save()

    state.transition(
        order.room_id, to=to, expected_from={RoomStatus.PLACING}, actor="system", mutate=mutate
    )


def _mark_sending(order: Order) -> bool:
    """Claim the send under the room lock. False if reconcile has already closed this attempt."""
    with transaction.atomic():
        room = GroupRoom.objects.select_for_update().get(pk=order.room_id)
        current = Order.objects.get(pk=order.pk)
        if (
            room.status != RoomStatus.PLACING
            or not current.is_current
            or current.placement_outcome != PlacementOutcome.SENDING
        ):
            return False
        order.send_count += 1
        order.first_sent_at = order.first_sent_at or timezone.now()
        order.save(update_fields=["send_count", "first_sent_at", "updated_at"])
    return True


def _close_unsent(order: Order) -> None:
    """Return to SYNCED only if, under the room lock, nothing has been sent."""

    def mutate(_: GroupRoom) -> None:
        current = Order.objects.get(pk=order.pk)
        if current.send_count:
            raise RoomStateConflict()
        current.placement_outcome = PlacementOutcome.REJECTED
        current.save()

    state.transition(
        order.room_id,
        to=RoomStatus.SYNCED,
        expected_from={RoomStatus.PLACING},
        actor="system",
        mutate=mutate,
    )


def _mark_unknown(order: Order) -> None:
    Order.objects.filter(pk=order.pk).update(placement_outcome=PlacementOutcome.AMBIGUOUS)


def _to_placed(order: Order, outcome: str) -> None:
    def mutate(room: GroupRoom) -> None:
        order.placement_outcome = outcome
        if order.payment_method == PaymentMethod.UPI:
            order.payment_state = PaymentState.PAID
        mark_placed(room, order)

    state.transition(
        order.room_id,
        to=RoomStatus.PLACED,
        expected_from={RoomStatus.PLACING},
        actor="system",
        mutate=mutate,
    )


def _to_pending(order: Order, outcome: str, result: food.PlaceResult | None) -> None:
    """UPI accepted (handles stored) or adopted (no handles: finish in the Swiggy app)."""
    now = timezone.now()

    def mutate(_: GroupRoom) -> None:
        order.placement_outcome = outcome
        cap = float(settings.PAYMENT_WALL_CLOCK_CAP_SECONDS)
        if result is None:
            order.payment_state = PaymentState.UNRESOLVED
        else:
            order.payment_state = PaymentState.PENDING
            order.swiggy_order_id = result.order_id or ""
            order.paas_id = result.paas_id or ""
            order.cart_id = result.cart_id or ""
            order.echo_lat = result.echo_lat or ""
            order.echo_lng = result.echo_lng or ""
            order.bridge_url = allowed_url(result.bridge_url) or ""
            if result.max_poll_ms:
                cap = min(cap, result.max_poll_ms / 1000)
        order.payment_deadline_at = now + timedelta(seconds=cap)
        order.save()

    state.transition(
        order.room_id,
        to=RoomStatus.PENDING_PAYMENT,
        expected_from={RoomStatus.PLACING},
        actor="system",
        mutate=mutate,
    )


def _accept(order: Order, result: food.PlaceResult) -> None:
    if order.payment_method == PaymentMethod.UPI and result.pending_payment:
        _to_pending(order, PlacementOutcome.ACCEPTED, result)
        return
    order.swiggy_order_id = result.order_id or ""
    if (
        order.payment_method == PaymentMethod.UPI
        and result.status.upper() not in CONFIRMED_STATUSES
    ):
        _to_pending(order, PlacementOutcome.ACCEPTED, None)  # no proof of payment
        return
    _to_placed(order, PlacementOutcome.ACCEPTED)


def _is_usable(order: Order, result: food.PlaceResult) -> bool:
    """A success envelope we can act on; anything else is treated as ambiguous."""
    if not result.order_id:
        return False
    if order.payment_method == PaymentMethod.UPI and result.pending_payment:
        return bool(result.paas_id)
    return not result.pending_payment


# ------------------------------------------------------------------------------ lookup
def _undecidable(order: food.FoodOrder, attempt: flows.PlacementAttempt) -> bool:
    """Could be this attempt, but lacks the restaurant or time needed to tell (ADR 0012)."""
    if order.order_id in attempt.known_order_ids:
        return False
    if order.total_paise is not None and order.total_paise != attempt.to_pay_paise:
        return False
    if order.restaurant_id:
        if order.restaurant_id != attempt.restaurant_id:
            return False
    elif order.restaurant_name and order.restaurant_name != attempt.restaurant_name:
        return False
    placed = order.placed_at
    if placed is not None and placed < attempt.first_sent_at - flows.PLACED_AT_SKEW:
        return False
    return placed is None or not (order.restaurant_id or order.restaurant_name)


def match_orders(found: food.FoodOrders, attempt: flows.PlacementAttempt) -> flows.LookupResult:
    """`flows.match_food_order`, except that an undecidable candidate makes the answer
    ambiguous: it must never count as "definitely absent" and allow a re-send."""
    if any(_undecidable(o, attempt) for o in found.orders):
        return flows.LookupResult("ambiguous")
    return flows.match_food_order(found, attempt)


def _known_ids() -> set[str]:
    return set(Order.objects.exclude(swiggy_order_id="").values_list("swiggy_order_id", flat=True))


async def _lookup(gateway: FoodGateway, room: GroupRoom, order: Order) -> flows.LookupResult:
    try:
        found = await gateway.active_orders(room.address_id)
    except Exception as exc:  # any failure means "unknown", never "not created"
        logger.warning("placement.lookup_failed", error_class=type(exc).__name__)
        return flows.LookupResult("ambiguous")
    attempt = flows.PlacementAttempt(
        restaurant_id=room.restaurant_id,
        restaurant_name=room.restaurant_name,
        first_sent_at=order.first_sent_at or order.created_at,
        to_pay_paise=order.to_pay_paise,
        known_order_ids=frozenset(await sync_to_async(_known_ids)()),
    )
    return match_orders(found, attempt)


def _adopt(order: Order, found: food.FoodOrder) -> None:
    order.swiggy_order_id = found.order_id
    status = (found.status or "").strip().upper()
    if order.payment_method == PaymentMethod.UPI and (
        found.looks_payment_pending or status not in CONFIRMED_STATUSES
    ):
        _to_pending(order, PlacementOutcome.ADOPTED, None)
    else:
        _to_placed(order, PlacementOutcome.ADOPTED)


# ------------------------------------------------------------------------------ results
def _result(order_id: UUID) -> tuple[int, dict[str, Any]]:
    order = Order.objects.select_related("room").get(pk=order_id)
    status = order.room.status
    payment = payment_out(order) if status == RoomStatus.PENDING_PAYMENT else None
    if status == RoomStatus.PENDING_PAYMENT:
        code, message = 202, PAY_COPY
    elif status == RoomStatus.PLACING:
        code, message = 202, CHECKING_COPY
    else:
        code, message = 201, PLACED_COPY
    return code, {
        "order_id": order.pk,
        "room_status": status,
        "payment": payment,
        "message": message,
    }


async def _reread_cart(gateway: FoodGateway, room: GroupRoom, order: Order) -> None:
    """(B) Nothing has been sent: any failure returns the room to SYNCED."""
    try:
        await gateway.preflight()
        cart = await gateway.get_cart(room.address_id, room.restaurant_name)
    except Exception:
        await sync_to_async(_close)(order, RoomStatus.SYNCED, PlacementOutcome.REJECTED)
        raise
    if snapshot.items_hash(cart) != order.items_hash or cart.to_pay_paise != order.to_pay_paise:
        await sync_to_async(_close)(order, RoomStatus.CART_CHANGED, PlacementOutcome.REJECTED)
        raise CartChanged()


def _unconfirmed_earlier(order: Order) -> Order | None:
    """An earlier attempt for this room that ended without knowing whether Swiggy took it."""
    return (
        Order.objects.filter(room_id=order.room_id, swiggy_status_text=UNCONFIRMED_COPY)
        .exclude(pk=order.pk)
        .order_by("-seq")
        .first()
    )


async def _refuse_if_earlier_order_exists(
    gateway: FoodGateway, room: GroupRoom, order: Order
) -> None:
    """Before the first send after an unconfirmed attempt, look that attempt up again."""
    earlier = await sync_to_async(_unconfirmed_earlier)(order)
    if earlier is None:
        return
    found = await _lookup(gateway, room, earlier)
    if found.outcome != "absent":
        await sync_to_async(_close_unsent)(order)
        raise SwiggyOrderUnconfirmed()


async def place(user: User, code: str, token: str) -> tuple[int, dict[str, Any]]:
    """Returns (HTTP status, body): 201 placed, 202 pending payment or still checking."""
    room, order = await sync_to_async(_begin)(user, code, token)
    gateway = rooms.host_gateway(room)
    await _reread_cart(gateway, room, order)
    await _refuse_if_earlier_order_exists(gateway, room, order)
    method: PlaceMethod = "Cash" if order.payment_method == PaymentMethod.COD else "UPI"
    while True:
        if not await sync_to_async(_mark_sending)(order):
            raise RoomStateConflict()
        try:
            result = await gateway.place(room.address_id, method)
        except Exception as exc:
            # A failed refresh after a 401 mid-send may hide a created order.
            lost_auth = isinstance(exc, SwiggyReauthRequired) and not isinstance(
                exc, SwiggySessionRevoked
            )
            if flows.is_ambiguous_failure(exc) or lost_auth or not isinstance(exc, SwiggyError):
                logger.warning("placement.ambiguous", error_class=type(exc).__name__)
            else:  # Swiggy did not take the order
                changed = getattr(exc, "reason", "") == "cart_changed"
                target = RoomStatus.CART_CHANGED if changed else RoomStatus.FAILED
                await sync_to_async(_close)(order, target, PlacementOutcome.REJECTED)
                if changed:
                    raise CartChanged() from None
                raise
        else:
            if result.status.upper() in REJECTED_STATUSES:
                await sync_to_async(_close)(order, RoomStatus.FAILED, PlacementOutcome.REJECTED)
                raise SwiggyToolError(None)
            if _is_usable(order, result):
                await sync_to_async(_accept)(order, result)
                break
        # Ambiguous. After a second ambiguous send there is no further lookup or send here.
        if order.send_count >= flows.MAX_SENDS:
            await sync_to_async(_mark_unknown)(order)
            break
        await sleep(retry_delay())
        found = await _lookup(gateway, room, order)
        if found.order is not None:
            await sync_to_async(_adopt)(order, found.order)
            break
        if found.outcome != "absent":
            await sync_to_async(_mark_unknown)(order)
            break
        # Definitely absent: exactly one re-send.
    return await sync_to_async(_result)(order.pk)


# ------------------------------------------------------------------------------ reconcile
def _claim_reconcile(order_id: UUID, *, force: bool) -> Order | None:
    """The PLACING attempt to look up now, or None (not due, or a request is still sending)."""
    now = timezone.now()
    due = Order.objects.filter(
        Q(placement_outcome=PlacementOutcome.AMBIGUOUS)
        | Q(placement_outcome=PlacementOutcome.SENDING, updated_at__lt=now - STALE_SENDING),
        pk=order_id,
        is_current=True,
        room__status=RoomStatus.PLACING,
    )
    if not force:
        due = due.filter(Q(last_lookup_at__isnull=True) | Q(last_lookup_at__lte=now - LOOKUP_EVERY))
    order = due.select_related("room", "room__host", "room__drop").first()
    if order is None:
        return None
    claimed = Order.objects.filter(pk=order.pk, last_lookup_at=order.last_lookup_at).update(
        last_lookup_at=now
    )
    return order if claimed else None


async def reconcile(order_id: UUID, *, force: bool = False) -> None:
    """Look up (never re-send) an attempt with an unknown outcome; fail it at the deadline."""
    order = await sync_to_async(_claim_reconcile)(order_id, force=force)
    if order is None:
        return
    room = order.room
    try:
        if order.send_count == 0:
            await sync_to_async(_close_unsent)(order)
            return
        found: food.FoodOrder | None = None
        try:
            found = (await _lookup(rooms.host_gateway(room), room, order)).order
        except Exception as exc:  # host disconnected: keep waiting for the deadline
            logger.warning("placement.reconcile_failed", error_class=type(exc).__name__)
        if found is not None:
            await sync_to_async(_adopt)(order, found)
        elif order.reconcile_until and timezone.now() >= order.reconcile_until:
            await sync_to_async(_close)(
                order, RoomStatus.FAILED, PlacementOutcome.REJECTED, UNCONFIRMED_COPY
            )
    except RoomStateConflict:
        return  # another request settled it first
