"""Diet heuristics (copilot-llm skill). Labels are always "likely" or "estimate".

- veg: only from the menu's veg flag.
- likely_jain: veg AND no excluded keyword in the name (configurable list).
- protein_rich: a protein keyword in the name.
Never calories, grams or other nutrition numbers.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING

from copilot import conf

if TYPE_CHECKING:
    from collections.abc import Iterable

    from copilot.domain import Candidate

LABEL_COPY = {
    "veg": "Veg",
    "likely_jain": "Likely Jain-friendly · confirm with restaurant",
    "protein_rich": "Protein-rich (estimate)",
}
DIET_NOTE = (
    "Diet labels are estimates from item names and the menu's veg flag. "
    "Jain-friendly items are likely, not certain: confirm with the restaurant. "
    "We never show calories or nutrition figures."
)
PRICE_NOTE = "Item prices from Swiggy menus. Delivery fees and taxes are added at checkout."
MEAT_WORDS = ("chicken", "mutton", "fish", "prawn", "lamb", "beef", "pork", "keema", "crab")


@lru_cache(maxsize=32)
def _pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(re.escape(w) for w in words), re.IGNORECASE)


def _has_any(name: str, words: tuple[str, ...]) -> bool:
    return bool(words) and bool(_pattern(words).search(name))


def labels(name: str, is_veg: bool | None) -> tuple[str, ...]:
    cfg = conf.planner()
    out: list[str] = []
    if is_veg is True:
        out.append("veg")
        if not _has_any(name, cfg.jain_exclude):
            out.append("likely_jain")
    if _has_any(name, cfg.protein_keywords):
        out.append("protein_rich")
    return tuple(out)


def allowed(candidate: Candidate, diet: Iterable[str]) -> bool:
    """Hard filter for the requested diet preferences (high_protein is soft, not a filter)."""
    prefs = set(diet)
    name = candidate.name
    if "jain" in prefs:
        return candidate.is_veg is True and "likely_jain" in labels(name, True)
    if "veg" in prefs:
        return candidate.is_veg is True
    if "eggetarian" in prefs:
        if candidate.is_veg is True:
            return True
        return _has_any(name, ("egg", "omelette", "anda")) and not _has_any(name, MEAT_WORDS)
    return True


def wants_protein(diet: Iterable[str]) -> bool:
    return "high_protein" in set(diet)
