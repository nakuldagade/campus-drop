"""Merging LLM-parsed notes into form constraints (contract #1: the form wins on conflict)."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from copilot.domain import DIET_PREFERENCES

if TYPE_CHECKING:
    from collections.abc import Iterable

    from copilot.domain import Constraints
    from copilot.llm.outputs import IntentChanges, ParsedConstraints

BASE_DIETS = ("veg", "jain", "eggetarian", "non_veg")
CUISINE_RE = re.compile(r"^[A-Za-z ]{2,30}$")
MAX_CUISINES = 5
STRICTNESS = {"non_veg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def clean_cuisines(values: Iterable[str]) -> tuple[str, ...]:
    out: list[str] = []
    for raw in values:
        v = " ".join(raw.split()).lower()
        if CUISINE_RE.match(v) and v not in out:
            out.append(v)
    return tuple(out[:MAX_CUISINES])


def clean_diet(values: Iterable[str]) -> tuple[str, ...]:
    """Known values only, at most one base diet (the first wins), high_protein kept."""
    out: list[str] = []
    for v in values:
        if v not in DIET_PREFERENCES or v in out:
            continue
        if v in BASE_DIETS and any(o in BASE_DIETS for o in out):
            continue
        out.append(v)
    return tuple(out)


def merge_diet(form: Iterable[str], parsed: Iterable[str]) -> tuple[str, ...]:
    """Notes may narrow the base diet (non_veg < eggetarian < veg < jain) or add high_protein,
    never loosen what the form asked for."""
    form_t, parsed_t = clean_diet(form), tuple(parsed)
    base = next((d for d in form_t if d in BASE_DIETS), None)
    for d in parsed_t:
        if d in STRICTNESS and (base is None or STRICTNESS[d] > STRICTNESS[base]):
            base = d
    out = [base] if base else []
    if "high_protein" in form_t or "high_protein" in parsed_t:
        out.append("high_protein")
    return tuple(out)


def _days(values: Iterable[int] | None, upper: int) -> tuple[int, ...] | None:
    if values is None:
        return None
    return tuple(sorted({d for d in values if 0 <= d <= upper}))


def merge_parsed(c: Constraints, parsed: ParsedConstraints) -> Constraints:
    """Parsed notes may only narrow or extend with allowed values; form fields win."""
    diet = merge_diet(c.diet, parsed.diet)
    like = clean_cuisines([*c.cuisines_like, *parsed.cuisines_like])
    avoid = clean_cuisines(
        [*c.cuisines_avoid, *(a for a in parsed.cuisines_avoid if a.lower() not in like)]
    )
    like = tuple(x for x in like if x not in avoid or x in c.cuisines_like)
    lunch = c.lunch_days
    parsed_lunch = _days(parsed.lunch_days, 4)
    if "lunch_days" not in c.explicit and parsed_lunch is not None and c.lunch_address_id:
        lunch = parsed_lunch
    dinner = c.dinner_days
    parsed_dinner = _days(parsed.dinner_days, 6)
    if "dinner_days" not in c.explicit and parsed_dinner is not None and c.dinner_address_id:
        dinner = parsed_dinner
    return replace(
        c, diet=diet, cuisines_like=like, cuisines_avoid=avoid, lunch_days=lunch, dinner_days=dinner
    )


def apply_changes(c: Constraints, changes: IntentChanges) -> Constraints:
    """Chat `replan`: the user is explicitly changing the plan, so changes replace values."""
    out = c
    if changes.diet is not None:
        out = replace(out, diet=clean_diet(changes.diet))
    if changes.lunch_days is not None and out.lunch_address_id:
        out = replace(out, lunch_days=_days(changes.lunch_days, 4) or ())
    if changes.dinner_days is not None and out.dinner_address_id:
        out = replace(out, dinner_days=_days(changes.dinner_days, 6) or ())
    if changes.cuisines_like is not None:
        out = replace(out, cuisines_like=clean_cuisines(changes.cuisines_like))
    if changes.cuisines_avoid is not None:
        out = replace(out, cuisines_avoid=clean_cuisines(changes.cuisines_avoid))
    return out
