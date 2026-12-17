"""The only writer of GroupRoom.status (ADR 0010).

`transition` runs in one transaction with the room row locked, checks the expected current status
and the ALLOWED table, increments `version`, applies the caller's `mutate`, appends a payload-free
RoomStatusEvent and supersedes confirmation tokens where the transition invalidates them.

Upstream (Swiggy) calls never run inside these transactions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from django.db import transaction
from django.utils import timezone

from core.models import ConfirmationPurpose, ConfirmationToken
from drop.errors import RoomStateConflict
from drop.models import GroupRoom, RoomActor, RoomStatus, RoomStatusEvent

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from uuid import UUID

    from core.errors import DomainError

    Mutate = Callable[[GroupRoom], None]

S = RoomStatus

ALLOWED: Final[dict[str, frozenset[str]]] = {
    S.DRAFT: frozenset({S.LOCKED, S.CANCELLED}),
    S.LOCKED: frozenset({S.SYNCED, S.CANCELLED}),
    S.SYNCED: frozenset({S.SYNCED, S.AWAITING_CONFIRM, S.LOCKED, S.CANCELLED}),
    S.AWAITING_CONFIRM: frozenset({S.PLACING, S.SYNCED, S.LOCKED, S.CANCELLED}),
    S.PLACING: frozenset({S.PLACED, S.PENDING_PAYMENT, S.FAILED, S.CART_CHANGED, S.SYNCED}),
    S.PENDING_PAYMENT: frozenset({S.PLACED, S.FAILED, S.CANCELLED, S.CART_CHANGED}),
    S.PLACED: frozenset({S.TRACKING, S.AT_POINT, S.HANDED_OVER, S.CANCELLED}),
    S.TRACKING: frozenset({S.AT_POINT, S.HANDED_OVER, S.CANCELLED}),
    S.AT_POINT: frozenset({S.HANDED_OVER}),
    S.CART_CHANGED: frozenset({S.SYNCED, S.LOCKED, S.CANCELLED}),
    S.FAILED: frozenset({S.SYNCED, S.LOCKED, S.CANCELLED}),
    S.HANDED_OVER: frozenset(),
    S.CANCELLED: frozenset(),
}

# States that hold the host's Swiggy cart (partial unique index drop_room_one_cart_holder).
CART_HOLDING: Final = frozenset({S.SYNCED, S.AWAITING_CONFIRM, S.PLACING, S.PENDING_PAYMENT})
EDITABLE_AFTER_LOCK: Final = frozenset(
    {S.LOCKED, S.SYNCED, S.AWAITING_CONFIRM, S.CART_CHANGED, S.FAILED}
)
SYNC_FROM: Final = frozenset({S.LOCKED, S.SYNCED, S.AWAITING_CONFIRM, S.CART_CHANGED, S.FAILED})
PLACED_OR_LATER: Final = frozenset({S.PLACED, S.TRACKING, S.AT_POINT, S.HANDED_OVER})
TERMINAL: Final = frozenset({S.HANDED_OVER, S.CANCELLED})


def is_allowed(source: str, target: str) -> bool:
    return target in ALLOWED.get(source, frozenset())


def _conflict(room: GroupRoom, detail: str | None = None) -> DomainError:
    return RoomStateConflict(detail, extra={"current_status": room.status, "version": room.version})


def _supersede_tokens(room: GroupRoom) -> None:
    ConfirmationToken.objects.filter(
        purpose=ConfirmationPurpose.FOOD_PLACE,
        subject_id=room.pk,
        consumed_at__isnull=True,
        superseded_at__isnull=True,
    ).update(superseded_at=timezone.now())


def transition(
    room_id: UUID,
    *,
    to: str,
    expected_from: Collection[str],
    actor: str,
    mutate: Mutate | None = None,
) -> GroupRoom:
    """Move the room to `to`. Raises RoomStateConflict (409) when the current status is not in
    `expected_from` or the pair is not in ALLOWED. `mutate` runs after `version` is incremented, so
    it sees the final version."""
    with transaction.atomic():
        room = GroupRoom.objects.select_for_update().get(pk=room_id)
        source = room.status
        if source not in expected_from:
            raise _conflict(room)
        if not is_allowed(source, to):
            raise _conflict(room, "That change is not allowed from the current status.")
        room.version += 1
        room.status = to
        if to == S.LOCKED and room.locked_at is None:
            room.locked_at = timezone.now()
        if mutate is not None:
            mutate(room)
        room.save()
        if source != to:
            RoomStatusEvent.objects.create(
                room=room, from_status=source, to_status=to, actor=RoomActor(actor)
            )
        if to in {S.SYNCED, S.LOCKED, S.CANCELLED} or (
            source == S.AWAITING_CONFIRM and to != S.PLACING
        ):
            _supersede_tokens(room)
        return room


def mutate_room(room_id: UUID, *, expected_from: Collection[str], mutate: Mutate) -> GroupRoom:
    """Change room fields without changing status (lines, re-confirmation): lock, check, bump
    `version`."""
    with transaction.atomic():
        room = GroupRoom.objects.select_for_update().get(pk=room_id)
        if room.status not in expected_from:
            raise _conflict(room)
        room.version += 1
        mutate(room)
        room.save()
        return room
