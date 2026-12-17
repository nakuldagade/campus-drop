"""Marshal queue and handover for food-court pre-orders (ADR 0021). Payload-free audit; wrong
codes are limited to 10 per 10 minutes per (marshal, slot), like drop handover (ADR 0018)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from campus.services import pickup_codes
from core.errors import Forbidden, NotFound
from core.models import AuditStatus, Role, RoleName
from core.services import audit
from drop.errors import AlreadyHandedOver, PickupAttemptsExceeded, PickupCodeInvalid
from fest.models import FestPickupSlot, FestPreorder, PreorderStatus
from fest.services.preorders import code_scope, point_out

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User

MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 600


def _slot(user: User, slot_id: UUID) -> FestPickupSlot:
    """A slot on the marshal's campus; only admins may act across campuses."""
    roles = set(Role.objects.filter(user=user).values_list("role", flat=True))
    if not roles & {RoleName.MARSHAL, RoleName.ADMIN}:
        raise Forbidden()
    slots = FestPickupSlot.objects.select_related("pickup_point__gate")
    if RoleName.ADMIN not in roles:
        if user.section is None:
            raise Forbidden("Set your section so we know your campus.")
        slots = slots.filter(event__campus_id=user.section.campus_id)
    slot = slots.filter(pk=slot_id).first()
    if slot is None:
        raise NotFound()
    return slot


def _row(order: FestPreorder) -> dict[str, Any]:
    parts = order.user.display_name.split()
    return {
        "preorder_id": order.pk,
        "vendor_name": order.vendor.name,
        "first_name": parts[0] if parts else "Student",
        "item_count": sum(line.quantity for line in order.lines.all()),
        "total_paise": order.total_paise,
        "status": order.status,
        "collected_at": order.collected_at,
    }


def _orders() -> Any:
    return FestPreorder.objects.select_related("user", "vendor").prefetch_related("lines")


def queue(user: User, slot_id: UUID) -> dict[str, Any]:
    slot = _slot(user, slot_id)
    active = _orders().filter(slot=slot).exclude(status=PreorderStatus.CANCELLED)
    rows = [_row(o) for o in active.order_by("created_at")]
    return {
        "slot": {
            "id": slot.pk,
            "starts_at": slot.starts_at,
            "ends_at": slot.ends_at,
            "pickup_point": point_out(slot.pickup_point),
        },
        "generated_at": timezone.now(),
        "preorders": rows,
        "counts": {
            "placed": sum(r["status"] == PreorderStatus.PLACED for r in rows),
            "collected": sum(r["status"] == PreorderStatus.COLLECTED for r in rows),
        },
    }


def handover(user: User, slot_id: UUID, code: str) -> dict[str, Any]:
    slot = _slot(user, slot_id)
    key = f"fest-handover-fail:{slot.pk}:{user.pk}"
    now = timezone.now()
    failures = [t for t in cache.get(key) or [] if now.timestamp() - t < FAILURE_WINDOW_SECONDS]
    if len(failures) >= MAX_FAILURES:
        wait = int(FAILURE_WINDOW_SECONDS - (now.timestamp() - failures[0])) + 1
        raise PickupAttemptsExceeded(retry_after_seconds=wait, extra={"attempts_remaining": 0})
    digest = pickup_codes.code_hash(code_scope(slot.pk), code)
    with transaction.atomic():
        order = (
            FestPreorder.objects.select_for_update()
            .filter(slot=slot, pickup_code_hash=digest, status=PreorderStatus.PLACED)
            .first()
        )
        if order is not None:
            order.status = PreorderStatus.COLLECTED
            order.collected_at = now
            order.collected_by = user
            order.save(update_fields=["status", "collected_at", "collected_by", "updated_at"])
    if order is None:
        cache.set(key, [*failures, now.timestamp()], FAILURE_WINDOW_SECONDS)
        audit.record("marshal.handover", status=AuditStatus.ERROR, user=user)
        done = FestPreorder.objects.filter(
            slot=slot, pickup_code_hash=digest, status=PreorderStatus.COLLECTED
        ).first()
        if done is not None and done.collected_at is not None:
            raise AlreadyHandedOver(extra={"handed_over_at": done.collected_at.isoformat()})
        remaining = max(0, MAX_FAILURES - len(failures) - 1)
        raise PickupCodeInvalid(extra={"attempts_remaining": remaining})
    audit.record("marshal.handover", status=AuditStatus.OK, user=user)
    result: dict[str, Any] = _row(_orders().get(pk=order.pk))
    return result
