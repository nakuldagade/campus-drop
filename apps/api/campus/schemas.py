from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from ninja import Schema


class CampusRefOut(Schema):
    id: UUID
    code: str
    name: str


class BreakSlotOut(Schema):
    weekday: Literal[0, 1, 2, 3, 4, 5, 6]  # 0 = Monday
    start_time: str  # "HH:MM", campus timezone
    end_time: str


class SectionOut(Schema):
    id: UUID
    code: str
    name: str
    is_demo: bool
    campus: CampusRefOut
    break_slots: list[BreakSlotOut]


class SectionsOut(Schema):
    sections: list[SectionOut]


class PickupPointOut(Schema):
    id: UUID
    name: str
    gate_number: int


class DropSectionOut(Schema):
    id: UUID
    code: str
    name: str
    is_demo: bool


class BatchingOut(Schema):
    available: Literal[False] = False
    label: Literal["Requires Swiggy dispatch integration"] = "Requires Swiggy dispatch integration"


class DropSummary(Schema):
    id: UUID
    date: str
    break_start: str
    delivery_target: datetime
    cutoff_at: datetime
    phase: Literal["open", "locked", "delivering", "closed", "cancelled"]
    sections: list[DropSectionOut]
    pickup_point: PickupPointOut
    open_room_count: int
    placed_order_count: int
    batching: BatchingOut


class TodaySectionOut(Schema):
    id: UUID
    code: str
    name: str
    campus_code: str
    is_demo: bool


class TodayOut(Schema):
    date: str
    now: datetime
    campus: CampusRefOut | None
    section: TodaySectionOut | None
    my_drop: DropSummary | None
    drops: list[DropSummary]
    has_breaks_today: bool


class ManifestEntryOut(Schema):
    short_ref: str
    restaurant_name: str
    status: str
    eta_text: str | None


class DropDetailOut(DropSummary):
    manifest: list[ManifestEntryOut]
