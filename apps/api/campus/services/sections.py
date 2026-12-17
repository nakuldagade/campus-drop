"""Section queries. No HTTP code."""

from __future__ import annotations

from typing import Any

from campus.models import Section


def list_active_sections() -> list[dict[str, Any]]:
    """Active sections sorted by campus code then section code, with their break slots."""
    sections = (
        Section.objects.filter(is_active=True)
        .select_related("campus")
        .prefetch_related("break_slots")
        .order_by("campus__code", "code")
    )
    return [
        {
            "id": s.id,
            "code": s.code,
            "name": s.name,
            "is_demo": s.is_demo,
            "campus": {"id": s.campus.id, "code": s.campus.code, "name": s.campus.name},
            "break_slots": [
                {
                    "weekday": b.weekday,
                    "start_time": b.start_time.strftime("%H:%M"),
                    "end_time": b.end_time.strftime("%H:%M"),
                }
                for b in sorted(s.break_slots.all(), key=lambda b: (b.weekday, b.start_time))
            ],
        }
        for s in sections
    ]
