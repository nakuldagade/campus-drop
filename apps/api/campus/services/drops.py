"""Drop windows (ADR 0013): idempotent window generation, merge, phase and the user's drop.

The phase is computed from the clock, never stored. No HTTP code, no Swiggy calls.
"""

from __future__ import annotations

import contextlib
import itertools
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from campus.models import BreakSlot, Campus, DropStatus, DropWindow, PickupPoint, Section
from drop.models import GroupRoom

if TYPE_CHECKING:
    from collections.abc import Iterable

DropPhase = Literal["open", "locked", "delivering", "closed", "cancelled"]
DELIVERING_MINUTES = 60
MERGE_MAX_GAP_MINUTES = 30
OPEN_ROOM_STATUSES = ("DRAFT", "LOCKED", "SYNCED", "AWAITING_CONFIRM", "PLACING")
PLACED_ROOM_STATUSES = ("PLACED", "TRACKING", "AT_POINT", "HANDED_OVER")
BATCHING = {"available": False, "label": "Requires Swiggy dispatch integration"}


class MergeRefused(Exception):  # noqa: N818 - a refusal, not an error condition
    """The windows cannot be merged (reason in str)."""


def campus_tz(campus: Campus) -> ZoneInfo:
    return ZoneInfo(campus.timezone)


def campus_today(campus: Campus, now: datetime | None = None) -> date:
    return (now or timezone.now()).astimezone(campus_tz(campus)).date()


def targets_for(campus: Campus, day: date, start: time) -> tuple[datetime, datetime]:
    """(delivery_target, cutoff_at) for a break start on `day`, in UTC-aware datetimes."""
    local = datetime.combine(day, start, tzinfo=campus_tz(campus))
    target = local + timedelta(minutes=settings.DROP_DELIVERY_OFFSET_MIN)
    return target, target - timedelta(minutes=settings.DROP_CUTOFF_LEAD_MIN)


def resolve(window: DropWindow) -> DropWindow:
    """Follow merged_into one level (merging into a merged window is refused)."""
    return window.merged_into if window.merged_into_id and window.merged_into else window


def phase(window: DropWindow, now: datetime | None = None) -> DropPhase:
    now = now or timezone.now()
    if window.status == DropStatus.CANCELLED:
        return "cancelled"
    if now < window.cutoff_at:
        return "open"
    if now < window.delivery_target:
        return "locked"
    if now < window.delivery_target + timedelta(minutes=DELIVERING_MINUTES):
        return "delivering"
    return "closed"


def active_pickup_point(campus: Campus) -> PickupPoint | None:
    """The campus's drop pickup point: its OLDEST active one (ADR 0013).

    Later points, such as the Fest food court's, are active too but must never take over the
    drop windows, so the choice is by age, not by name."""
    return campus.pickup_points.filter(is_active=True).order_by("created_at", "name").first()


@transaction.atomic
def ensure_windows(campus: Campus, day: date) -> list[DropWindow]:
    """One window per distinct break start of the campus's active sections on `day`.

    Idempotent. Sections whose window was merged are attached to the merge target."""
    point = active_pickup_point(campus)
    if point is None:
        return []
    slots = (
        BreakSlot.objects.filter(
            section__campus=campus, section__is_active=True, weekday=day.weekday()
        )
        .select_related("section")
        .order_by("start_time")
    )
    by_start: dict[time, list[Section]] = {}
    for slot in slots:
        by_start.setdefault(slot.start_time, []).append(slot.section)
    created_any = False
    for start, sections in by_start.items():
        # One window per distinct start, whichever pickup point it was made for: reuse it.
        window = (
            DropWindow.objects.filter(campus=campus, date=day, break_start=start)
            .order_by("created_at")
            .first()
        )
        if window is None:
            target, cutoff = targets_for(campus, day, start)
            window, created = DropWindow.objects.get_or_create(
                campus=campus,
                pickup_point=point,
                date=day,
                break_start=start,
                defaults={"delivery_target": target, "cutoff_at": cutoff},
            )
            created_any = created_any or created
        resolve(window).sections.add(*sections)
    if created_any and campus.auto_merge_gap_minutes > 0:
        _auto_merge(campus, day)
    return list(
        DropWindow.objects.filter(campus=campus, date=day, merged_into__isnull=True)
        .select_related("pickup_point__gate")
        .order_by("delivery_target")
    )


def _auto_merge(campus: Campus, day: date) -> None:
    gap = timedelta(minutes=campus.auto_merge_gap_minutes)
    windows = list(
        DropWindow.objects.filter(
            campus=campus, date=day, merged_into__isnull=True, status=DropStatus.SCHEDULED
        ).order_by("break_start")
    )
    cluster: list[DropWindow] = []

    def flush() -> None:
        if len(cluster) > 1:
            with contextlib.suppress(MergeRefused):
                merge_windows(cluster)

    last: datetime | None = None
    for window in windows:
        start = datetime.combine(day, window.break_start)
        if last is not None and start - last > gap:
            flush()
            cluster = []
        cluster.append(window)
        last = start
    flush()


@transaction.atomic
def merge_windows(windows: Iterable[DropWindow], now: datetime | None = None) -> DropWindow:
    """Merge neighbouring windows into the earliest one (admin action, ADR 0013).

    target.delivery_target = latest break_start + 5 min; the others get merged_into = target.
    Refused when windows differ in campus, pickup point or date, are not neighbours within 30
    minutes, are cancelled or already merged, are past cut-off, or any room is past DRAFT."""
    now = now or timezone.now()
    ids = [w.pk for w in windows]
    locked = list(DropWindow.objects.select_for_update().filter(pk__in=ids).order_by("break_start"))
    if len(locked) < 2:
        raise MergeRefused("Select at least two windows.")
    first = locked[0]
    for w in locked:
        if (w.campus_id, w.pickup_point_id, w.date) != (
            first.campus_id,
            first.pickup_point_id,
            first.date,
        ):
            raise MergeRefused("Windows must share campus, pickup point and date.")
        if w.merged_into_id or w.status != DropStatus.SCHEDULED:
            raise MergeRefused("A window is already merged or cancelled.")
        if now >= w.cutoff_at:
            raise MergeRefused("A window is past its cut-off.")
    for earlier, later in itertools.pairwise(locked):
        gap = datetime.combine(first.date, later.break_start) - datetime.combine(
            first.date, earlier.break_start
        )
        if gap > timedelta(minutes=MERGE_MAX_GAP_MINUTES):
            raise MergeRefused("Windows are more than 30 minutes apart.")
    if (
        GroupRoom.objects.filter(drop__in=locked)
        .exclude(status__in=["DRAFT", "CANCELLED"])
        .exists()
    ):
        raise MergeRefused("A room in these windows is already past DRAFT.")
    target = first
    others = locked[1:]
    target_time, cutoff = targets_for(target.campus, target.date, locked[-1].break_start)
    for w in others:
        target.sections.add(*w.sections.all())
        w.sections.clear()
        GroupRoom.objects.filter(drop=w).update(drop=target)
        w.merged_into = target
        w.save(update_fields=["merged_into", "updated_at"])
    target.delivery_target = target_time
    target.cutoff_at = cutoff
    target.save(update_fields=["delivery_target", "cutoff_at", "updated_at"])
    return target


def my_drop(
    user_section: Section | None, day: date, now: datetime | None = None
) -> DropWindow | None:
    """The section's drop on `day` (via its break slots), following merged_into.

    A section can have several break slots a day. Pick the first drop still open for orders; if
    none is open, the first one in progress (locked or delivering, so tracking stays reachable);
    otherwise the latest one, so a finished day shows its last drop rather than its first.
    """
    if user_section is None:
        return None
    now = now or timezone.now()
    slots = BreakSlot.objects.filter(section=user_section, weekday=day.weekday()).order_by(
        "start_time"
    )
    candidates: list[DropWindow] = []
    for slot in slots:
        window = (
            DropWindow.objects.filter(
                campus=user_section.campus, date=day, break_start=slot.start_time
            )
            .select_related("pickup_point__gate", "merged_into__pickup_point__gate")
            .first()
        )
        if window is not None:
            candidates.append(resolve(window))
    if not candidates:
        return None
    for wanted in (("open",), ("locked", "delivering")):
        for window in candidates:
            if phase(window, now) in wanted:
                return window
    return candidates[-1]


def summaries(windows: Iterable[DropWindow], now: datetime | None = None) -> list[dict[str, Any]]:
    """DropSummary dicts (contract section 3), with pooling counts in two queries."""
    windows = list(windows)
    now = now or timezone.now()
    counts: dict[Any, dict[str, Any]] = {
        row["drop_id"]: dict(row)
        for row in GroupRoom.objects.filter(drop__in=windows)
        .values("drop_id")
        .annotate(
            open_count=Count("id", filter=Q(status__in=OPEN_ROOM_STATUSES)),
            placed_count=Count("id", filter=Q(status__in=PLACED_ROOM_STATUSES)),
        )
    }
    out = []
    sections = {w.pk: list(w.sections.all()) for w in windows}
    for w in windows:
        row = counts.get(w.pk, {})
        point = w.pickup_point
        out.append(
            {
                "id": w.pk,
                "date": w.date.isoformat(),
                "break_start": w.break_start.strftime("%H:%M"),
                "delivery_target": w.delivery_target,
                "cutoff_at": w.cutoff_at,
                "phase": phase(w, now),
                "sections": [
                    {"id": s.pk, "code": s.code, "name": s.name, "is_demo": s.is_demo}
                    for s in sorted(sections[w.pk], key=lambda s: s.code)
                ],
                "pickup_point": {
                    "id": point.pk,
                    "name": point.name,
                    "gate_number": point.gate.number,
                },
                "open_room_count": row.get("open_count", 0),
                "placed_order_count": row.get("placed_count", 0),
                "batching": BATCHING,
            }
        )
    return out


def summary(window: DropWindow, now: datetime | None = None) -> dict[str, Any]:
    return summaries([window], now)[0]
