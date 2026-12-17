"""GET orders/{id}/track: at most one `track_food_order` per order per 10 s across all callers."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from drop.errors import RoomStateConflict
from drop.models import Order, RoomStatus
from drop.services import orders, rooms, state
from drop.services.urls import allowed_url
from swiggy.errors import SwiggyNotConnected, SwiggyReauthRequired

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User
    from drop.models import GroupRoom
    from swiggy.tools import food

LIVE = frozenset({RoomStatus.PLACED, RoomStatus.TRACKING, RoomStatus.AT_POINT})
# Exact values only: "reached restaurant" or "undelivered" must not send the group to the gate.
ARRIVED_WORDS = frozenset({"DELIVERED", "ORDER_DELIVERED", "ARRIVED", "COMPLETED"})


def target_status(current: str, swiggy_status: str | None) -> str | None:
    """The room status a successful poll moves to, if any."""
    text = (swiggy_status or "").upper()
    if "CANCEL" in text:
        wanted = RoomStatus.CANCELLED
    elif text.strip().replace(" ", "_") in ARRIVED_WORDS:
        wanted = RoomStatus.AT_POINT
    else:
        wanted = RoomStatus.TRACKING
    return wanted if wanted != current and state.is_allowed(current, wanted) else None


def _plan(user: User, order_id: UUID) -> tuple[Order, bool]:
    order, _ = orders.load_order(user, order_id)
    status = order.room.status
    if not order.is_current or status not in LIVE | {RoomStatus.HANDED_OVER}:
        raise RoomStateConflict(extra={"current_status": status, "version": order.room.version})
    if status == RoomStatus.HANDED_OVER or not order.swiggy_order_id:
        return order, False
    now = timezone.now()
    claimed = Order.objects.filter(
        Q(last_tracked_at__isnull=True)
        | Q(last_tracked_at__lte=now - timedelta(seconds=settings.TRACK_POLL_MIN_SECONDS)),
        pk=order.pk,
    ).update(last_tracked_at=now)
    return order, bool(claimed)


def _apply(order_id: UUID, tracked: food.TrackedOrder) -> None:
    Order.objects.filter(pk=order_id).update(
        eta_text=(tracked.eta_text or "")[:120],
        swiggy_status_text=(tracked.order_status or "")[:64],
        track_url=allowed_url(tracked.track_url) or "",
    )
    order = Order.objects.select_related("room").get(pk=order_id)
    current = order.room.status
    target = target_status(current, tracked.order_status)
    if target is None:
        return

    def mutate(room: GroupRoom) -> None:
        if target == RoomStatus.CANCELLED:
            room.cancel_reason = "swiggy_cancelled"

    try:
        state.transition(
            order.room_id, to=target, expected_from={current}, actor="system", mutate=mutate
        )
    except RoomStateConflict:
        return  # handed over or moved by a parallel request


def _response(order_id: UUID, *, cached: bool) -> dict[str, Any]:
    order = Order.objects.select_related("room").get(pk=order_id)
    return {
        "order_id": order.pk,
        "room_status": order.room.status,
        "swiggy_status_text": order.swiggy_status_text or None,
        "eta_text": order.eta_text or None,
        "track_url": order.track_url or None,
        "fetched_at": order.last_tracked_at or order.placed_at,
        "cached": cached,
        "next_poll_after_ms": settings.TRACK_POLL_MIN_SECONDS * 1000,
        "powered_by_swiggy": True,
    }


async def track(user: User, order_id: UUID) -> dict[str, Any]:
    order, due = await sync_to_async(_plan)(user, order_id)
    if due:
        try:
            result = await rooms.host_gateway(order.room).track(order.swiggy_order_id)
        except (SwiggyNotConnected, SwiggyReauthRequired):
            raise SwiggyReauthRequired(rooms.HOST_RECONNECT) from None
        tracked = next(
            (t for t in result.orders if t.order_id == order.swiggy_order_id),
            result.orders[0] if len(result.orders) == 1 else None,
        )
        if tracked is not None and tracked.order_id in (None, order.swiggy_order_id):
            await sync_to_async(_apply)(order.pk, tracked)
    return await sync_to_async(_response)(order.pk, cached=not due)
