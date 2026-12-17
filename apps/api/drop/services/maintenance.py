"""Work behind the lock_due_rooms and reconcile_placements commands."""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from asgiref.sync import sync_to_async
from django.db import transaction
from django.utils import timezone

from core.models import AuditStatus
from core.services import audit
from drop.errors import RoomStateConflict
from drop.models import CartLine, GroupRoom, Order, RoomStatus
from drop.services import placement, state, sync

if TYPE_CHECKING:
    from uuid import UUID

logger = structlog.get_logger(__name__)
BATCH = 50


def lock_due() -> list[UUID]:
    """Lock every DRAFT room past cut-off, in batches that skip rows locked elsewhere."""
    locked: list[UUID] = []
    while True:
        with transaction.atomic():
            ids = list(
                GroupRoom.objects.select_for_update(skip_locked=True, of=("self",))
                .filter(status=RoomStatus.DRAFT, drop__cutoff_at__lte=timezone.now())
                .order_by("created_at")
                .values_list("pk", flat=True)[:BATCH]
            )
            for room_id in ids:
                state.transition(
                    room_id,
                    to=RoomStatus.LOCKED,
                    expected_from={RoomStatus.DRAFT},
                    actor="system",
                )
        locked.extend(ids)
        if len(ids) < BATCH:
            return locked


def _sync_plan(room_id: UUID) -> GroupRoom | None:
    room = GroupRoom.objects.filter(
        pk=room_id, status=RoomStatus.LOCKED, host__isnull=False
    ).first()
    if room is None or not CartLine.objects.filter(room=room).exists():
        return None
    sync.check_cart_free(room)
    return room


async def sync_locked(room_ids: list[UUID]) -> int:
    """Host-cart sync for freshly locked rooms. A failure leaves the room LOCKED (audited)."""
    done = 0
    for room_id in room_ids:
        try:
            room = await sync_to_async(_sync_plan)(room_id)
            if room is None:
                continue
            lines = await sync_to_async(sync.merged_lines)(room)
            await sync.push_cart(room, lines)
            done += 1
        except Exception as exc:
            logger.warning("cutoff.sync_failed", error_class=type(exc).__name__)
            await sync_to_async(audit.record)(
                "cutoff.sync", status=AuditStatus.ERROR, error_class=type(exc).__name__
            )
    return done


def _unknown_orders() -> list[UUID]:
    return list(
        Order.objects.filter(is_current=True, room__status=RoomStatus.PLACING).values_list(
            "pk", flat=True
        )
    )


async def reconcile_all() -> int:
    ids = await sync_to_async(_unknown_orders)()
    for order_id in ids:
        try:
            await placement.reconcile(order_id, force=True)
        except RoomStateConflict:
            continue
    return len(ids)
