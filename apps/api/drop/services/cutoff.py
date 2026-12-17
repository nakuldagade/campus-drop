"""Lazy cut-off lock (ADR 0013). Never calls Swiggy."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from django.utils import timezone

from drop.errors import RoomStateConflict
from drop.models import GroupRoom, RoomStatus
from drop.services import state

if TYPE_CHECKING:
    from datetime import datetime


def is_due(room: GroupRoom, now: datetime | None = None) -> bool:
    """A DRAFT room whose drop has reached its cut-off (the boundary itself counts)."""
    return room.status == RoomStatus.DRAFT and (now or timezone.now()) >= room.drop.cutoff_at


def lock_if_due(room: GroupRoom, now: datetime | None = None) -> GroupRoom:
    """Return the room, locked first if it is due. A concurrent change is not an error."""
    if not is_due(room, now):
        return room
    with contextlib.suppress(RoomStateConflict):
        state.transition(
            room.pk, to=RoomStatus.LOCKED, expected_from={RoomStatus.DRAFT}, actor="system"
        )
    return GroupRoom.objects.select_related(*LOAD).get(pk=room.pk)


LOAD = ("drop__pickup_point__gate", "drop__campus", "host", "split_from")
