"""Marshal queue and handover (#28, #29, ADR 0018). Payload-free: never codes, phones or
addresses; failed codes are limited to 10 per 10 minutes per (marshal, drop)."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.utils import timezone

from campus.models import DropStatus, DropWindow
from campus.services import drops, pickup_codes
from campus.services.today import short_ref
from core.errors import Forbidden, NotFound
from core.models import AuditStatus, Role, RoleName
from core.services import audit
from drop.errors import AlreadyHandedOver, PickupAttemptsExceeded, PickupCodeInvalid
from drop.models import CartLine, GroupRoom, Order, RoomStatus
from drop.services import state
from drop.services.placed import code_scope

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User

QUEUE_STATUSES = state.PLACED_OR_LATER
HANDOVER_FROM = frozenset({RoomStatus.PLACED, RoomStatus.TRACKING, RoomStatus.AT_POINT})
NEAR = timedelta(minutes=90)
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 600


def require_marshal(user: User) -> None:
    if not Role.objects.filter(user=user, role__in=[RoleName.MARSHAL, RoleName.ADMIN]).exists():
        raise Forbidden()


def _campus_id(user: User) -> UUID | None:
    """The marshal's campus (their section's). Only admins may act without one."""
    if user.section is not None:
        return user.section.campus_id
    if Role.objects.filter(user=user, role=RoleName.ADMIN).exists():
        return None
    raise Forbidden("Set your section so we know your campus.")


def _window(user: User, drop_id: UUID | None) -> DropWindow | None:
    campus_id = _campus_id(user)
    windows = DropWindow.objects.select_related("pickup_point__gate")
    if campus_id is not None:
        windows = windows.filter(campus_id=campus_id)
    if drop_id is not None:
        window = windows.filter(pk=drop_id).first()
        if window is None:
            raise NotFound()
        return window
    now = timezone.now()
    near = windows.filter(
        status=DropStatus.SCHEDULED,
        merged_into__isnull=True,
        delivery_target__range=(now - NEAR, now + NEAR),
    )
    return min(near, key=lambda w: abs(w.delivery_target - now), default=None)


def queue(user: User, drop_id: UUID | None) -> dict[str, Any]:
    require_marshal(user)
    window = _window(user, drop_id)
    orders: list[dict[str, Any]] = []
    if window is not None:
        current = (
            Order.objects.filter(
                is_current=True, room__drop=window, room__status__in=QUEUE_STATUSES
            )
            .select_related("room", "room__host")
            .annotate(
                members=Count("room__members", distinct=True),
            )
            .order_by("placed_at")
        )
        items = dict(
            CartLine.objects.filter(room__drop=window)
            .values_list("room_id")
            .annotate(total=Sum("quantity"))
        )
        orders = [_row(o, o.members, items.get(o.room_id, 0)) for o in current]
    statuses = [o["room_status"] for o in orders]
    return {
        "drop": drops.summary(window) if window else None,
        "generated_at": timezone.now(),
        "orders": orders,
        "counts": {
            "placed": sum(s in {RoomStatus.PLACED, RoomStatus.TRACKING} for s in statuses),
            "at_point": statuses.count(RoomStatus.AT_POINT),
            "handed_over": statuses.count(RoomStatus.HANDED_OVER),
        },
        "batching": drops.BATCHING,
    }


def _first_name(room: GroupRoom) -> str:
    if room.host is None:
        return "Deleted user"
    parts = room.host.display_name.split()
    return parts[0] if parts else "Student"


def _row(order: Order, members: int, items: int) -> dict[str, Any]:
    return {
        "order_id": order.pk,
        "short_ref": short_ref(order.room_id),
        "host_first_name": _first_name(order.room),
        "member_count": members,
        "item_count": items,
        "room_status": order.room.status,
        "eta_text": order.eta_text or None,
        "placed_at": order.placed_at,
        "handed_over_at": order.handed_over_at,
    }


# ------------------------------------------------------------------------------ handover
def _key(user: User, drop_id: UUID) -> str:
    return f"handover-fail:{drop_id}:{user.pk}"


def _failures(user: User, drop_id: UUID) -> list[float]:
    now = timezone.now().timestamp()
    stored = cache.get(_key(user, drop_id)) or []
    return [t for t in stored if now - t < FAILURE_WINDOW_SECONDS]


def _record_failure(user: User, drop_id: UUID) -> None:
    failures = [*_failures(user, drop_id), timezone.now().timestamp()]
    cache.set(_key(user, drop_id), failures, FAILURE_WINDOW_SECONDS)
    audit.record("marshal.handover", status=AuditStatus.ERROR, user=user)


def handover(user: User, drop_id: UUID, code: str) -> dict[str, Any]:
    require_marshal(user)
    window = _window(user, drop_id)
    assert window is not None  # noqa: S101 - _window raises for an unknown drop_id
    failures = _failures(user, window.pk)
    if len(failures) >= MAX_FAILURES:
        wait = int(FAILURE_WINDOW_SECONDS - (timezone.now().timestamp() - failures[0])) + 1
        raise PickupAttemptsExceeded(retry_after_seconds=wait, extra={"attempts_remaining": 0})
    digest = pickup_codes.code_hash(code_scope(window.pk), code)
    matches = Order.objects.filter(drop=window, pickup_code_hash=digest).select_related(
        "room", "room__host"
    )
    order = next(
        (
            o
            for o in matches
            if o.is_current and o.handed_over_at is None and o.room.status in HANDOVER_FROM
        ),
        None,
    )
    if order is None:
        _record_failure(user, window.pk)
        done = next((o for o in matches if o.handed_over_at is not None), None)
        if done is not None and done.handed_over_at is not None:
            raise AlreadyHandedOver(extra={"handed_over_at": done.handed_over_at.isoformat()})
        raise PickupCodeInvalid(
            extra={"attempts_remaining": max(0, MAX_FAILURES - len(failures) - 1)}
        )
    now = timezone.now()

    def mutate(_: GroupRoom) -> None:
        order.refresh_from_db()
        order.handed_over_at = now
        order.handed_over_by = user
        order.save(update_fields=["handed_over_at", "handed_over_by", "updated_at"])

    state.transition(
        order.room_id,
        to=RoomStatus.HANDED_OVER,
        expected_from=HANDOVER_FROM,
        actor="marshal",
        mutate=mutate,
    )
    audit.record("marshal.handover", status=AuditStatus.OK, user=user)
    items = (
        CartLine.objects.filter(room_id=order.room_id).filter(Q()).aggregate(total=Sum("quantity"))
    )
    return {
        "order_id": order.pk,
        "short_ref": short_ref(order.room_id),
        "host_first_name": _first_name(order.room),
        "item_count": items["total"] or 0,
        "handed_over_at": now,
    }
