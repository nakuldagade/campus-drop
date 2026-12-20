"""GET campus/today and GET drops/{id} view models. No HTTP code."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.utils import timezone

from campus.models import BreakSlot, DropWindow
from campus.services import drops
from core.services.profile import section_summary
from drop.models import GroupRoom

if TYPE_CHECKING:
    import datetime as dt

    from core.models import User

MANIFEST_STATUSES = (
    "PLACING",
    "PENDING_PAYMENT",
    "PLACED",
    "TRACKING",
    "AT_POINT",
    "HANDED_OVER",
)


def short_ref(room_id: Any) -> str:
    """4 letters derived from the room id (no names)."""
    n = int(getattr(room_id, "int", room_id))
    letters = []
    for _ in range(4):
        n, rem = divmod(n, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(letters)


def today_view(user: User, debug_date: dt.date | None = None) -> dict[str, Any]:
    now = timezone.now()
    section = user.section
    if section is None:
        day = debug_date if (debug_date and settings.DEBUG) else timezone.localdate()
        return {
            "date": day.isoformat(),
            "now": now,
            "campus": None,
            "section": None,
            "my_drop": None,
            "drops": [],
            "has_breaks_today": False,
        }
    campus = section.campus
    day = debug_date if (debug_date and settings.DEBUG) else drops.campus_today(campus, now)
    windows = drops.ensure_windows(campus, day)
    mine = drops.my_drop(section, day, now)
    needed = {w.pk: w for w in windows}
    if mine is not None:
        needed.setdefault(mine.pk, mine)
    summaries = {s["id"]: s for s in drops.summaries(needed.values(), now)}
    has_breaks = BreakSlot.objects.filter(section=section, weekday=day.weekday()).exists()
    return {
        "date": day.isoformat(),
        "now": now,
        "campus": {"id": campus.pk, "code": campus.code, "name": campus.name},
        "section": section_summary(section),
        "my_drop": summaries[mine.pk] if mine is not None else None,
        "drops": [summaries[w.pk] for w in windows],
        "has_breaks_today": has_breaks,
    }


def drop_detail(user: User, drop_id: Any) -> dict[str, Any] | None:
    """DropSummary plus the labelled pooling manifest. None for unknown ids or other campuses."""
    if user.section is None:
        return None
    window = (
        DropWindow.objects.filter(pk=drop_id, campus_id=user.section.campus_id)
        .select_related("pickup_point__gate")
        .first()
    )
    if window is None:
        return None
    rooms = (
        GroupRoom.objects.filter(drop=window, status__in=MANIFEST_STATUSES)
        .prefetch_related("orders")
        .order_by("created_at")
    )
    manifest = []
    for room in rooms:
        current = next((o for o in room.orders.all() if o.is_current), None)
        manifest.append(
            {
                "short_ref": short_ref(room.pk),
                "restaurant_name": room.restaurant_name,
                "status": room.status,
                "eta_text": (current.eta_text or None) if current else None,
            }
        )
    return {**drops.summary(window), "manifest": manifest}
