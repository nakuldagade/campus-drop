"""Copilot request/response schemas (docs/api-contract-m2.md sections 3-4)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from ninja import Schema
from pydantic import Field, StringConstraints, field_validator, model_validator

Slot = Literal["lunch", "dinner"]
DietLabel = Literal["veg", "likely_jain", "protein_rich"]
DietPreference = Literal["veg", "jain", "eggetarian", "non_veg", "high_protein"]
AddressId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Cuisine = Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{2,30}$")]


def _unique_days(values: list[int] | None, upper: int) -> list[int] | None:
    if values is None:
        return None
    if any(d < 0 or d > upper for d in values):
        raise ValueError(f"days must be between 0 and {upper}")
    if len(set(values)) != len(values):
        raise ValueError("days must be unique")
    return sorted(values)


class PlanIn(Schema):
    budget_paise: int = Field(ge=10_000, le=2_000_000)
    diet: list[DietPreference] | None = Field(default=None, max_length=5)
    lunch_days: list[int] | None = Field(default=None, max_length=5)
    dinner_days: list[int] | None = Field(default=None, max_length=7)
    lunch_address_id: AddressId | None = None
    dinner_address_id: AddressId | None = None
    cuisines_like: list[Cuisine] = Field(default_factory=list, max_length=5)
    cuisines_avoid: list[Cuisine] = Field(default_factory=list, max_length=5)
    notes: str | None = Field(default=None, max_length=300)
    week_start: date | None = None

    @field_validator("lunch_days")
    @classmethod
    def _lunch(cls, v: list[int] | None) -> list[int] | None:
        return _unique_days(v, 4)

    @field_validator("dinner_days")
    @classmethod
    def _dinner(cls, v: list[int] | None) -> list[int] | None:
        return _unique_days(v, 6)

    @field_validator("week_start")
    @classmethod
    def _monday(cls, v: date | None) -> date | None:
        if v is not None and v.weekday() != 0:
            raise ValueError("week_start must be a Monday")
        return v

    @model_validator(mode="after")
    def _addresses(self) -> PlanIn:
        lunch = [0, 1, 2, 3, 4] if self.lunch_days is None else self.lunch_days
        if lunch and not self.lunch_address_id:
            raise ValueError("lunch_address_id is required when lunch_days is not empty")
        if self.dinner_days and not self.dinner_address_id:
            raise ValueError("dinner_address_id is required when dinner_days is not empty")
        if not lunch and not self.dinner_days:
            raise ValueError("choose at least one lunch or dinner day")
        return self


class RestaurantRef(Schema):
    id: str
    name: str


class PlanItemOut(Schema):
    id: UUID
    day: int
    date: date
    slot: Slot
    restaurant: RestaurantRef
    menu_item_id: str
    name: str
    price_paise: int
    is_veg: bool | None
    diet_labels: list[DietLabel]
    price_fetched_at: datetime
    scheduled_room_code: str | None
    can_schedule: bool


class SlotOut(Schema):
    slot: Slot
    item: PlanItemOut | None


class DayOut(Schema):
    day: int
    date: date
    slots: list[SlotOut]


class ConstraintsOut(Schema):
    diet: list[DietPreference]
    lunch_days: list[int]
    dinner_days: list[int]
    cuisines_like: list[str]
    cuisines_avoid: list[str]


class SpendOut(Schema):
    planned_paise: int
    ordered_paise: int


class NotesOut(Schema):
    price: str
    diet: str


class PlanOut(Schema):
    id: UUID
    week_start: date
    status: Literal["active", "archived"]
    mode: Literal["ai", "fallback"]
    budget_paise: int
    total_paise: int
    remaining_paise: int
    constraints: ConstraintsOut
    days: list[DayOut]
    explanation: str
    explanation_source: Literal["llm", "template"]
    spend: SpendOut
    notes: NotesOut
    generated_at: datetime
    turns_left_today: int
    powered_by_swiggy: Literal[True] = True


class CurrentPlanOut(Schema):
    plan: PlanOut | None


class ChatIn(Schema):
    message: str = Field(min_length=1, max_length=500)
    plan_id: UUID | None = None


class ChatOut(Schema):
    reply: str
    action: Literal["replanned", "swapped", "budget_changed", "explained", "clarify", "none"]
    plan: PlanOut | None
    turns_left_today: int


class SwapIn(Schema):
    preference: Literal["cheaper", "different_restaurant", "any"] = "any"


class ScheduleIn(Schema):
    item_id: UUID
    mode: Literal["auto", "join", "create"] = "auto"
    room_code: str | None = Field(default=None, pattern=r"^[0-9A-Za-z]{6}$")
    replace_swiggy_cart_ack: Literal[True] | None = None


class ScheduleOut(Schema):
    room_code: str
    created: bool
    drop: dict[str, Any]
    item: PlanItemOut
    message: str
