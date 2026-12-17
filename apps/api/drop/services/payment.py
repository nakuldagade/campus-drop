"""GET orders/{id}/payment-status: the UPI loop (ADR 0016).

At most one `check_payment_status` per request and none within 5 s of the last (30 s once
unresolved). `confirm_order` at most once, only when asked for or at the wall-clock cap, and
never for a failed or refunded payment.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from drop.errors import HostOnly, PaymentNotPending, RoomStateConflict
from drop.models import Order, PaymentMethod, PaymentState, RoomStatus
from drop.services import orders, placement, rooms, state
from drop.services.payment_out import payment_out
from drop.services.placed import mark_placed, wipe_payment_echo
from swiggy.errors import SwiggyError
from swiggy.tools.payments import PaymentHandles

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User
    from drop.models import GroupRoom

logger = structlog.get_logger(__name__)

UNRESOLVED_RECHECK = timedelta(seconds=30)
FAILED_CONFIRM = frozenset({"FAILED", "REJECTED", "CANCELLED"})
TERMINAL = frozenset(
    {
        PaymentState.PAID,
        PaymentState.FAILED,
        PaymentState.CANCELLED,
        PaymentState.REFUND_INITIATED,
        PaymentState.CART_CHANGED,
    }
)
# upstream state -> (room status, payment state): none of these ever calls confirm_order.
CLOSED = {
    "failed": (RoomStatus.FAILED, PaymentState.FAILED),
    "refund_initiated": (RoomStatus.CANCELLED, PaymentState.REFUND_INITIATED),
    "cancelled": (RoomStatus.CANCELLED, PaymentState.CANCELLED),
    "cart_changed": (RoomStatus.CART_CHANGED, PaymentState.CART_CHANGED),
}


def _plan(user: User, order_id: UUID) -> tuple[Order, bool]:
    """(order, whether an upstream check is due now). Claims the check slot atomically."""
    order, member = orders.load_order(user, order_id)
    if not member.is_host:
        raise HostOnly()
    if order.payment_method != PaymentMethod.UPI:
        raise PaymentNotPending()
    if order.room.status != RoomStatus.PENDING_PAYMENT or not order.is_current:
        if order.payment_state in TERMINAL:
            return order, False
        raise PaymentNotPending()
    now = timezone.now()
    wait = (
        UNRESOLVED_RECHECK
        if order.payment_state == PaymentState.UNRESOLVED
        else timedelta(milliseconds=settings.PAYMENT_POLL_MIN_MS)
    )
    claimed = Order.objects.filter(
        Q(last_payment_check_at__isnull=True) | Q(last_payment_check_at__lte=now - wait),
        pk=order.pk,
    ).update(last_payment_check_at=now)
    return order, bool(claimed)


def _claim_confirm(order: Order) -> bool:
    return bool(
        Order.objects.filter(pk=order.pk, confirm_order_called_at__isnull=True).update(
            confirm_order_called_at=timezone.now()
        )
    )


def _placed(order: Order) -> None:
    def mutate(room: GroupRoom) -> None:
        order.refresh_from_db()
        order.payment_state = PaymentState.PAID
        mark_placed(room, order)

    state.transition(
        order.room_id,
        to=RoomStatus.PLACED,
        expected_from={RoomStatus.PENDING_PAYMENT},
        actor="system",
        mutate=mutate,
    )


def _closed(order: Order, to: str, payment_state: str) -> None:
    def mutate(room: GroupRoom) -> None:
        order.refresh_from_db()
        order.payment_state = payment_state
        wipe_payment_echo(order)
        order.save()
        if to == RoomStatus.CANCELLED:
            room.cancel_reason = "swiggy_cancelled"

    state.transition(
        order.room_id,
        to=to,
        expected_from={RoomStatus.PENDING_PAYMENT},
        actor="system",
        mutate=mutate,
    )


def _unresolved(order: Order) -> None:
    Order.objects.filter(pk=order.pk, payment_state=PaymentState.PENDING).update(
        payment_state=PaymentState.UNRESOLVED, bridge_url=""
    )


async def _confirm_once(order: Order, handles: PaymentHandles) -> bool:
    """True if this call used the single confirm_order."""
    if not await sync_to_async(_claim_confirm)(order):
        return False
    try:
        await rooms.host_gateway(order.room).confirm(handles)
    except SwiggyError as exc:
        logger.warning("payment.confirm_failed", error_class=type(exc).__name__)
    return True


async def _confirm_paid(order: Order, handles: PaymentHandles) -> bool:
    """True only if Swiggy accepted the confirmation of a paid order."""
    await sync_to_async(_claim_confirm)(order)
    try:
        confirmed = await rooms.host_gateway(order.room).confirm(handles)
    except SwiggyError as exc:
        logger.warning("payment.confirm_failed", error_class=type(exc).__name__)
        return False
    return confirmed.confirmed is not False and confirmed.status.upper() not in FAILED_CONFIRM


async def _check(order: Order) -> None:
    handles = PaymentHandles(
        server="food",
        paas_id=order.paas_id,
        order_id=order.swiggy_order_id,
        address_id=order.room.address_id,
        cart_id=order.cart_id or None,
        echo_lat=order.echo_lat or None,
        echo_lng=order.echo_lng or None,
    )
    result = await rooms.host_gateway(order.room).check_payment(handles)
    status = result.state
    if status == "paid":
        # Placed only once confirmation succeeds; confirm_order is idempotent on live (ADR 0016).
        if not result.requires_confirmation or await _confirm_paid(order, handles):
            await sync_to_async(_placed)(order)
    elif status in CLOSED:
        await sync_to_async(_closed)(order, *CLOSED[status])
    elif order.payment_state != PaymentState.UNRESOLVED:
        if result.requires_confirmation and await _confirm_once(order, handles):
            return
        deadline = order.payment_deadline_at
        if deadline and timezone.now() >= deadline and not await _confirm_once(order, handles):
            await sync_to_async(_unresolved)(order)


async def _check_adopted(order: Order) -> None:
    """An adopted UPI order has no payment handles: watch it in get_food_orders instead."""
    found = await rooms.host_gateway(order.room).active_orders(order.room.address_id)
    for item in found.orders:
        if item.order_id != order.swiggy_order_id or item.looks_payment_pending:
            continue
        status = (item.status or "").strip().upper()
        if status in placement.CONFIRMED_STATUSES:
            await sync_to_async(_placed)(order)
        elif status in placement.REJECTED_STATUSES:
            await sync_to_async(_closed)(order, *CLOSED["failed"])


def _response(order_id: UUID) -> dict[str, Any]:
    order = Order.objects.select_related("room").get(pk=order_id)
    return {
        "order_id": order.pk,
        "room_status": order.room.status,
        "payment": payment_out(order),
    }


async def payment_status(user: User, order_id: UUID) -> dict[str, Any]:
    order, due = await sync_to_async(_plan)(user, order_id)
    if due:
        try:
            if order.paas_id:
                await _check(order)
            else:
                await _check_adopted(order)
        except RoomStateConflict:
            pass  # a parallel poll settled it
    return await sync_to_async(_response)(order.pk)
