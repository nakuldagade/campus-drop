"""Copilot domain types shared by the graph, services and evals. Money is integer paise."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from datetime import date, datetime

Slot = Literal["lunch", "dinner"]
SLOTS: tuple[Slot, ...] = ("lunch", "dinner")
SourceTool = Literal["get_restaurant_menu", "search_menu"]
DIET_LABELS = ("veg", "likely_jain", "protein_rich")
DIET_PREFERENCES = ("veg", "jain", "eggetarian", "non_veg", "high_protein")


@dataclass(frozen=True)
class Candidate:
    """One orderable menu item as a Swiggy tool returned it (the only source of prices)."""

    restaurant_id: str
    restaurant_name: str
    menu_item_id: str
    name: str
    price_paise: int
    is_veg: bool | None
    category: str
    source_tool: SourceTool
    fetched_at: datetime
    rating: float | None = None
    distance_km: float | None = None
    cuisines: tuple[str, ...] = ()

    @property
    def key(self) -> tuple[str, str]:
        return (self.restaurant_id, self.menu_item_id)


@dataclass(frozen=True)
class LedgerEntry:
    price_paise: int
    tool: SourceTool
    fetched_at: datetime


Ledger = dict[tuple[str, str], LedgerEntry]


def record(ledger: Ledger, candidate: Candidate) -> None:
    ledger[candidate.key] = LedgerEntry(
        candidate.price_paise, candidate.source_tool, candidate.fetched_at
    )


@dataclass(frozen=True, order=True)
class SlotKey:
    day: int  # 0 = Monday
    slot: Slot


@dataclass(frozen=True)
class Scored:
    candidate: Candidate
    score: float
    labels: tuple[str, ...]


@dataclass(frozen=True)
class Pick:
    key: SlotKey
    candidate: Candidate
    labels: tuple[str, ...]


@dataclass
class Constraints:
    budget_paise: int
    diet: tuple[str, ...] = ()
    lunch_days: tuple[int, ...] = (0, 1, 2, 3, 4)
    dinner_days: tuple[int, ...] = ()
    cuisines_like: tuple[str, ...] = ()
    cuisines_avoid: tuple[str, ...] = ()
    lunch_address_id: str = ""
    dinner_address_id: str = ""
    week_start: date | None = None
    notes: str | None = None
    explicit: frozenset[str] = field(default_factory=frozenset)  # form fields the user sent

    def slots(self) -> list[SlotKey]:
        keys = [SlotKey(d, "lunch") for d in self.lunch_days]
        keys += [SlotKey(d, "dinner") for d in self.dinner_days]
        return sorted(keys)

    def address_for(self, slot: Slot) -> str:
        return self.lunch_address_id if slot == "lunch" else self.dinner_address_id

    def to_json(self) -> dict[str, list[str] | list[int]]:
        """Our validated constraint schema only (no Swiggy data, no free text)."""
        return {
            "diet": list(self.diet),
            "lunch_days": list(self.lunch_days),
            "dinner_days": list(self.dinner_days),
            "cuisines_like": list(self.cuisines_like),
            "cuisines_avoid": list(self.cuisines_avoid),
        }


def plan_total(picks: list[Pick]) -> int:
    return sum(p.candidate.price_paise for p in picks)
