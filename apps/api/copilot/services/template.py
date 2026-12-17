"""Template explanation: the non-AI fallback, built from plan numbers only."""

from __future__ import annotations

from typing import TYPE_CHECKING

from copilot.services.money import format_inr

if TYPE_CHECKING:
    from collections.abc import Sequence

    from copilot.domain import Pick


def explanation(picks: Sequence[Pick], *, budget_paise: int, total_paise: int) -> str:
    n = len(picks)
    meals = "meal" if n == 1 else "meals"
    remaining = budget_paise - total_paise
    text = (
        f"Here are {n} {meals} within your {format_inr(budget_paise)} budget, cheapest options "
        f"first, totalling {format_inr(total_paise)} with {format_inr(remaining)} left for "
        "delivery fees and taxes."
    )
    if any("likely_jain" in p.labels for p in picks):
        text += " Jain-friendly labels are likely, not certain: confirm with the restaurant."
    return text


def allowed_amounts(picks: Sequence[Pick], *, budget_paise: int, total_paise: int) -> set[int]:
    amounts = {p.candidate.price_paise for p in picks}
    amounts |= {budget_paise, total_paise, budget_paise - total_paise}
    return amounts
