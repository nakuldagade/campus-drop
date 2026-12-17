"""Knapsack-style assembly (ADR 0019). Pure Python; total ≤ budget is guaranteed by construction.

1. Start from the cheapest valid item per slot. If that sum is over budget: BudgetInfeasible.
2. Greedy single-slot upgrades by objective gain per paise, while the total stays at or under
   cap = max(headroom·budget, starting sum). The starting sum is ≤ budget, so cap ≤ budget.
3. The objective is Σ score minus variety penalties: the same item twice in a week, and more than
   two meals from one restaurant, are avoided wherever an affordable alternative exists.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from copilot.domain import Pick, Scored, SlotKey
from copilot.errors import BudgetInfeasible, NoCandidates, ValidateFailed

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from copilot.domain import Slot

REPEAT_PENALTY = 1.0  # > any score difference: never repeat when an alternative fits
RESTAURANT_PENALTY = 0.3
MAX_PER_RESTAURANT = 2
MAX_STEPS = 500
EPS = 1e-9


def slot_label(key: SlotKey) -> str:
    return f"{key.day}:{key.slot}"


def _cheapest(options: Sequence[Scored]) -> Scored:
    return min(
        options,
        key=lambda s: (
            s.candidate.price_paise,
            -s.score,
            s.candidate.name,
            s.candidate.menu_item_id,
        ),
    )


def _item_pen(count: int) -> float:
    return REPEAT_PENALTY * max(0, count - 1)


def _rest_pen(count: int) -> float:
    return RESTAURANT_PENALTY * max(0, count - MAX_PER_RESTAURANT)


class _State:
    def __init__(self, chosen: list[Scored]) -> None:
        self.chosen = chosen
        self.items: Counter[tuple[str, str]] = Counter(s.candidate.key for s in chosen)
        self.rests: Counter[str] = Counter(s.candidate.restaurant_id for s in chosen)
        self.total = sum(s.candidate.price_paise for s in chosen)

    def delta(self, i: int, new: Scored) -> float:
        old = self.chosen[i]
        ok, nk = old.candidate.key, new.candidate.key
        gain = new.score - old.score
        if ok != nk:
            gain -= _item_pen(self.items[nk] + 1) - _item_pen(self.items[nk])
            gain -= _item_pen(self.items[ok] - 1) - _item_pen(self.items[ok])
        orr, nr = old.candidate.restaurant_id, new.candidate.restaurant_id
        if orr != nr:
            gain -= _rest_pen(self.rests[nr] + 1) - _rest_pen(self.rests[nr])
            gain -= _rest_pen(self.rests[orr] - 1) - _rest_pen(self.rests[orr])
        return gain

    def apply(self, i: int, new: Scored) -> None:
        old = self.chosen[i]
        self.items[old.candidate.key] -= 1
        self.rests[old.candidate.restaurant_id] -= 1
        self.items[new.candidate.key] += 1
        self.rests[new.candidate.restaurant_id] += 1
        self.total += new.candidate.price_paise - old.candidate.price_paise
        self.chosen[i] = new


def assemble(
    slots: Sequence[SlotKey],
    ranked: Mapping[Slot, Sequence[Scored]],
    *,
    budget_paise: int,
    headroom_bp: int,
) -> list[Pick]:
    keys = sorted(slots)
    if not keys:
        return []
    empty = [slot_label(k) for k in keys if not ranked.get(k.slot)]
    if empty:
        raise NoCandidates(empty)
    state = _State([_cheapest(ranked[k.slot]) for k in keys])
    if state.total > budget_paise:
        raise BudgetInfeasible(state.total, [slot_label(k) for k in keys])
    cap = max((budget_paise * headroom_bp) // 10_000, state.total)
    cap = min(cap, budget_paise)

    for _ in range(MAX_STEPS):
        best: tuple[tuple[int, float, float], int, Scored] | None = None
        for i, key in enumerate(keys):
            current = state.chosen[i]
            for option in ranked[key.slot]:
                if option.candidate.key == current.candidate.key:
                    continue
                cost = option.candidate.price_paise - current.candidate.price_paise
                if state.total + cost > cap:
                    continue
                gain = state.delta(i, option)
                if gain <= EPS:
                    continue
                rank_key = (1, gain, float(-cost)) if cost <= 0 else (0, gain / cost, gain)
                if best is None or rank_key > best[0]:
                    best = (rank_key, i, option)
        if best is None:
            break
        state.apply(best[1], best[2])

    picks = [Pick(k, s.candidate, s.labels) for k, s in zip(keys, state.chosen, strict=True)]
    if sum(p.candidate.price_paise for p in picks) > budget_paise:  # pragma: no cover - invariant
        raise ValidateFailed()
    return picks


def best_replacement(
    options: Sequence[Scored],
    *,
    exclude: set[tuple[str, str]],
    max_price_paise: int,
    accept: Callable[[Scored], bool] | None = None,
) -> Scored | None:
    """Highest-ranked option not excluded, within `max_price_paise` and accepted (options are
    pre-sorted best first)."""
    for option in options:
        if option.candidate.key in exclude or option.candidate.price_paise > max_price_paise:
            continue
        if accept is not None and not accept(option):
            continue
        return option
    return None
