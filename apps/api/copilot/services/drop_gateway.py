"""Copilot's only door into Campus Drop (M1). The Copilot never syncs, confirms or places: it may
create or join a DRAFT room and add one line through the rooms service.

INTEGRATION POINT (backend-engineer, drop app): `drop/services/rooms.py` does not yet expose the
create/join/set-lines service functions, and `campus/services/drops.py::ensure_windows` is not
there yet. Until they land, `get_gateway()` returns `PendingDropGateway`, which reports
`schedule-not-allowed` with reason `drops_unavailable` and `can_schedule=false`. When they land,
implement `RoomsServiceGateway` against them (same method names) and return it from
`get_gateway()`. Spend (`ordered_paise`) already reads the drop models, which exist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from django.apps import apps
from django.db.models import Sum

from campus.models import BreakSlot
from copilot.errors import ScheduleNotAllowed

if TYPE_CHECKING:
    from core.models import User

PLACED_STATUSES = ("PLACED", "TRACKING", "AT_POINT", "HANDED_OVER")


@dataclass(frozen=True)
class DropRef:
    id: str
    date: date
    summary: dict[str, Any] = field(default_factory=dict)  # contract DropSummary


@dataclass(frozen=True)
class RoomRef:
    id: str
    code: str


class DropGateway(Protocol):
    def drop_open(self, user: User, day: date) -> bool:
        """Sync and cheap: used for `can_schedule` when serialising a plan."""
        ...

    async def open_drop(self, user: User, day: date) -> DropRef:
        """ensure_windows(campus, day), then the user's drop for that day in phase `open`.
        Raises drop-not-open (or schedule-not-allowed) otherwise."""
        ...

    async def joinable_rooms(
        self, user: User, drop: DropRef, restaurant_id: str
    ) -> list[RoomRef]: ...

    async def create_room(
        self, user: User, drop: DropRef, *, restaurant_id: str, address_id: str
    ) -> RoomRef: ...

    async def join_room(self, user: User, code: str) -> RoomRef: ...

    async def add_line(self, user: User, room: RoomRef, *, menu_item_id: str) -> None:
        """Add quantity 1 to my lines (menu-cache price, orderability, cap, version bump)."""
        ...


def has_break(user: User, weekday: int) -> bool:
    if user.section_id is None:
        return False
    return BreakSlot.objects.filter(section_id=user.section_id, weekday=weekday).exists()


def ordered_paise(user: User, week_start: date) -> int:
    """Σ my SplitEntry.amount_due_paise on current drop orders PLACED..HANDED_OVER this week."""
    if not apps.is_installed("drop"):
        return 0
    split_entry = apps.get_model("drop", "SplitEntry")
    total = split_entry.objects.filter(
        member__user=user,
        order__is_current=True,
        order__room__status__in=PLACED_STATUSES,
        order__drop__date__gte=week_start,
        order__drop__date__lte=week_start + timedelta(days=6),
    ).aggregate(total=Sum("amount_due_paise"))["total"]
    return int(total or 0)


class PendingDropGateway:
    """Used until the M1 rooms service exposes create/join/lines (see module docstring)."""

    def drop_open(self, user: User, day: date) -> bool:
        return False

    async def open_drop(self, user: User, day: date) -> DropRef:
        raise ScheduleNotAllowed(
            "drops_unavailable", "Scheduling into a drop is not available yet."
        )

    async def joinable_rooms(self, user: User, drop: DropRef, restaurant_id: str) -> list[RoomRef]:
        return []

    async def create_room(
        self, user: User, drop: DropRef, *, restaurant_id: str, address_id: str
    ) -> RoomRef:
        raise ScheduleNotAllowed("drops_unavailable")

    async def join_room(self, user: User, code: str) -> RoomRef:
        raise ScheduleNotAllowed("drops_unavailable")

    async def add_line(self, user: User, room: RoomRef, *, menu_item_id: str) -> None:
        raise ScheduleNotAllowed("drops_unavailable")


_override: DropGateway | None = None


def get_gateway() -> DropGateway:
    return _override if _override is not None else PendingDropGateway()


def set_gateway(gateway: DropGateway | None) -> None:
    """Tests and the future rooms-service wiring install a gateway here."""
    global _override  # noqa: PLW0603
    _override = gateway
