"""Pydantic schemas for every LLM output. The LLM never returns items, IDs or prices."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DietPref = Literal["veg", "jain", "eggetarian", "non_veg", "high_protein"]
Cuisine = str


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ParsedConstraints(_Strict):
    """What `parse_constraints` may contribute. Form fields win on conflict (contract #1)."""

    diet: list[DietPref] = Field(default_factory=list, max_length=5)
    lunch_days: list[int] | None = Field(default=None, max_length=5)
    dinner_days: list[int] | None = Field(default=None, max_length=7)
    cuisines_like: list[Cuisine] = Field(default_factory=list, max_length=5)
    cuisines_avoid: list[Cuisine] = Field(default_factory=list, max_length=5)


class Explanation(_Strict):
    text: str = Field(min_length=1, max_length=600)


class IntentChanges(_Strict):
    diet: list[DietPref] | None = None
    lunch_days: list[int] | None = None
    dinner_days: list[int] | None = None
    cuisines_like: list[Cuisine] | None = None
    cuisines_avoid: list[Cuisine] | None = None


class ChatIntent(_Strict):
    intent: Literal["replan", "swap", "set_budget", "explain", "clarify", "none"]
    changes: IntentChanges | None = None
    day: int | None = Field(default=None, ge=0, le=6)
    slot: Literal["lunch", "dinner"] | None = None
    preference: Literal["cheaper", "different_restaurant", "any"] | None = None
    budget_rupees: int | None = Field(default=None, ge=0, le=100000)
    question: str | None = Field(default=None, max_length=300)
