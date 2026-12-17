"""Cap arithmetic in integer paise (our product rule: Rs 1,000, not a Swiggy limit)."""

from __future__ import annotations

from typing import Literal

CAP_PAISE = 100_000
WARN_BP = 8000

CapState = Literal["ok", "warn", "blocked"]


def cap_ratio_bp(total_paise: int) -> int:
    """Basis points of the cap used (8000 = 80 percent)."""
    return total_paise * 10_000 // CAP_PAISE


def cap_state(total_paise: int) -> CapState:
    if total_paise > CAP_PAISE:
        return "blocked"
    return "warn" if cap_ratio_bp(total_paise) >= WARN_BP else "ok"
