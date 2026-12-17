"""Copilot's only door into Campus Drop (M1). The Copilot never syncs, confirms or places: it may
create or join a DRAFT room and add one line through the M1 rooms service.

`RoomsServiceGateway` calls `drop.services.rooms` (create_room, join_room, put_lines) and
`campus.services.drops` (ensure_windows, my_drop, phase, summary), so every M1 rule applies
unchanged: profile check, drop phase, one hosted room per drop, saved-address and radius checks,
menu-cache price and orderability, the ₹1,000 cap and the version bump. `PendingDropGateway`
remains for environments without the drop app.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from asgiref.sync import sync_to_async
from django.apps import apps
from django.db.models import Sum

from campus.models import BreakSlot
from campus.services import drops
from copilot.errors import ScheduleNotAllowed
from drop.errors import DropNotOpen, VersionConflict
from drop.schemas import LineIn
from drop.services import rooms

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

    async def cancel_room(self, user: User, room: RoomRef) -> None: ...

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

    async def cancel_room(self, user: User, room: RoomRef) -> None:
        raise ScheduleNotAllowed("drops_unavailable")

    async def add_line(self, user: User, room: RoomRef, *, menu_item_id: str) -> None:
        raise ScheduleNotAllowed("drops_unavailable")


class RoomsServiceGateway:
    """Adapter over the M1 services (drop/ and campus/ belong to the M1 lane: call, never edit)."""

    def drop_open(self, user: User, day: date) -> bool:
        section = user.section
        if section is None:
            return False
        window = drops.my_drop(section, day)
        if window is None:  # windows are created lazily; a future day with a break will open
            return day > drops.campus_today(section.campus)
        return drops.phase(window) == "open"

    @staticmethod
    def _open_drop(user: User, day: date) -> DropRef:
        section = user.section
        if section is None:
            raise ScheduleNotAllowed("no_break", "Your section has no break that day.")
        drops.ensure_windows(section.campus, day)
        window = drops.my_drop(section, day)
        if window is None:
            raise ScheduleNotAllowed("no_break", "Your section has no break that day.")
        current = drops.phase(window)
        if current != "open":
            raise DropNotOpen(extra={"phase": current})
        return DropRef(str(window.pk), window.date, drops.summary(window))

    async def open_drop(self, user: User, day: date) -> DropRef:
        return await sync_to_async(self._open_drop)(user, day)

    async def joinable_rooms(self, user: User, drop: DropRef, restaurant_id: str) -> list[RoomRef]:
        group_room = apps.get_model("drop", "GroupRoom")

        section_id = user.section_id
        if section_id is None:
            return []

        def query() -> list[RoomRef]:
            rows = group_room.objects.filter(
                drop_id=uuid.UUID(drop.id),
                restaurant_id=restaurant_id,
                status="DRAFT",
                host__section_id=section_id,  # never auto-join a stranger's room
            ).values_list("pk", "invite_code")
            return [RoomRef(str(pk), code) for pk, code in rows]

        return await sync_to_async(query)()

    async def create_room(
        self, user: User, drop: DropRef, *, restaurant_id: str, address_id: str
    ) -> RoomRef:
        state = await rooms.create_room(
            user,
            drop_id=uuid.UUID(drop.id),
            restaurant_id=restaurant_id,
            address_id=address_id,
            ack=True,  # the caller enforced replace_swiggy_cart_ack
            split_from_code=None,
            move_my_lines=None,
        )
        return RoomRef(str(state["id"]), str(state["code"]))

    async def join_room(self, user: User, code: str) -> RoomRef:
        state = await sync_to_async(rooms.join_room)(user, code)
        return RoomRef(str(state["id"]), str(state["code"]))

    async def cancel_room(self, user: User, room: RoomRef) -> None:
        await rooms.cancel_room(user, room.code)

    async def add_line(self, user: User, room: RoomRef, *, menu_item_id: str) -> None:
        """Keep my existing lines and add one of this item (one retry on a version race)."""
        for attempt in range(2):
            state = await rooms.state_for(user, room.code)
            me = state["me"]["member_id"]
            quantities: dict[str, int] = {}
            for line in state["lines"]:
                if line["member_id"] == me:
                    quantities[line["menu_item_id"]] = int(line["quantity"])
            quantities[menu_item_id] = min(20, quantities.get(menu_item_id, 0) + 1)
            lines = [LineIn(menu_item_id=k, quantity=v) for k, v in quantities.items()]
            try:
                await rooms.put_lines(
                    user, room.code, if_match=int(state["version"]), member_id=None, lines=lines
                )
                return
            except VersionConflict:
                if attempt == 1:
                    raise


_override: DropGateway | None = None


def get_gateway() -> DropGateway:
    if _override is not None:
        return _override
    if apps.is_installed("drop"):
        return RoomsServiceGateway()
    return PendingDropGateway()


def set_gateway(gateway: DropGateway | None) -> None:
    """Tests and the future rooms-service wiring install a gateway here."""
    global _override  # noqa: PLW0603
    _override = gateway
