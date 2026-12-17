"""The validate node (ADR 0019): a hard gate before anything is persisted or shown.

- Every selected (restaurant_id, menu_item_id, price_paise) is in the provenance ledger of the
  address that slot is delivered to.
- Σ price ≤ budget.
- Diet labels are recomputed from diet.py and every item still passes the diet filter.
A failure is a bug: log `copilot.validate_failed` (no payload) and raise ValidateFailed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from copilot.errors import ValidateFailed
from copilot.services import diet

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from copilot.domain import Constraints, Ledger, Pick, Slot

logger = structlog.get_logger("copilot.validate")


def problems(picks: Sequence[Pick], ledgers: Mapping[Slot, Ledger], c: Constraints) -> list[str]:
    found: list[str] = []
    keys = [p.key for p in picks]
    if len(set(keys)) != len(keys):
        found.append("duplicate_slot")
    if set(keys) != set(c.slots()):
        found.append("slots_mismatch")
    for p in picks:
        entry = ledgers.get(p.key.slot, {}).get(p.candidate.key)
        if entry is None:
            found.append("not_in_ledger")
        elif entry.price_paise != p.candidate.price_paise:
            found.append("price_mismatch")
        if p.candidate.price_paise <= 0:
            found.append("non_positive_price")
        if tuple(p.labels) != diet.labels(p.candidate.name, p.candidate.is_veg):
            found.append("labels_mismatch")
        if not diet.allowed(p.candidate, c.diet):
            found.append("diet_violation")
    if sum(p.candidate.price_paise for p in picks) > c.budget_paise:
        found.append("over_budget")
    return found


def validate(picks: Sequence[Pick], ledgers: Mapping[Slot, Ledger], c: Constraints) -> None:
    found = problems(picks, ledgers, c)
    if found:
        logger.error("copilot.validate_failed", reasons=sorted(set(found)))
        raise ValidateFailed()
