"""Deterministic ranking (ADR 0019). Pure Python: no LLM, no I/O.

Hard filters: diet (veg/Jain need the menu veg flag; Jain also excludes keywords) and
cuisines_avoid. Then

    score = 0.5·price_fit + 0.3·diet_soft + 0.1·rating_norm + 0.1·distance_norm
    price_fit = max(0, 1 - |p - target| / target), target = headroom·budget / meals

Ties break by (score desc, price asc, name, id).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from copilot.domain import Scored
from copilot.services import diet

if TYPE_CHECKING:
    from collections.abc import Iterable

    from copilot.domain import Candidate, Constraints

MAX_DISTANCE_KM = 5.0


def target_paise(budget_paise: int, meals: int, headroom_bp: int) -> int:
    return max(1, (budget_paise * headroom_bp) // (10_000 * max(meals, 1)))


def _avoided(candidate: Candidate, avoid: Iterable[str]) -> bool:
    haystack = " ".join([candidate.name, candidate.category, *candidate.cuisines]).lower()
    return any(word.lower() in haystack for word in avoid if word)


def passes(candidate: Candidate, c: Constraints) -> bool:
    return diet.allowed(candidate, c.diet) and not _avoided(candidate, c.cuisines_avoid)


def score(candidate: Candidate, labels: tuple[str, ...], *, target: int, protein: bool) -> float:
    price_fit = max(0.0, 1.0 - abs(candidate.price_paise - target) / target)
    diet_soft = 1.0 if protein and "protein_rich" in labels else 0.0
    rating_norm = (
        min(max(candidate.rating, 0.0), 5.0) / 5.0 if candidate.rating is not None else 0.5
    )
    distance_norm = (
        1.0 - min(max(candidate.distance_km, 0.0), MAX_DISTANCE_KM) / MAX_DISTANCE_KM
        if candidate.distance_km is not None
        else 0.5
    )
    return round(0.5 * price_fit + 0.3 * diet_soft + 0.1 * rating_norm + 0.1 * distance_norm, 6)


def sort_key(s: Scored) -> tuple[float, int, str, str]:
    return (-s.score, s.candidate.price_paise, s.candidate.name, s.candidate.menu_item_id)


def rank(pool: Iterable[Candidate], c: Constraints, *, headroom_bp: int) -> list[Scored]:
    """Filtered and scored candidates for one slot type, best first. Duplicates are dropped."""
    meals = max(len(c.slots()), 1)
    target = target_paise(c.budget_paise, meals, headroom_bp)
    protein = diet.wants_protein(c.diet)
    seen: set[tuple[str, str]] = set()
    out: list[Scored] = []
    for cand in pool:
        if cand.key in seen or not passes(cand, c):
            continue
        seen.add(cand.key)
        tags = diet.labels(cand.name, cand.is_veg)
        out.append(Scored(cand, score(cand, tags, target=target, protein=protein), tags))
    return sorted(out, key=sort_key)
