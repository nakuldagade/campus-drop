from __future__ import annotations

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
