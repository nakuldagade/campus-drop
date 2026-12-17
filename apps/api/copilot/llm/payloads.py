"""The only serialisers allowed to build LLM prompts (ADR 0019, DPDP minimisation).

Allowlist: item names, prices (as ₹ text), veg flag and diet labels; constraint values from our
own schema; the user's free text after `scrub`. Never addresses, restaurant/menu/order/user IDs,
emails or display names. Menu data is fenced in <menu_data> and must be treated as data.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from copilot.services.minimise import scrub
from copilot.services.money import format_inr

if TYPE_CHECKING:
    from collections.abc import Sequence

    from copilot.domain import Constraints, Pick

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE = re.compile(r"[<>`{}\[\]\\]")
NAME_MAX = 80


def safe_name(name: str) -> str:
    """Menu text is untrusted: no tags, braces or control characters, one line, bounded."""
    cleaned = _UNSAFE.sub(" ", _CONTROL.sub(" ", name))
    return " ".join(cleaned.split())[:NAME_MAX]


@dataclass(frozen=True)
class PromptItem:
    day: str
    slot: str
    n: str
    p: str
    v: bool | None
    t: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "day": self.day,
            "slot": self.slot,
            "n": self.n,
            "p": self.p,
            "v": self.v,
            "t": list(self.t),
        }


def prompt_items(picks: Sequence[Pick]) -> list[PromptItem]:
    return [
        PromptItem(
            day=DAY_NAMES[p.key.day],
            slot=p.key.slot,
            n=safe_name(p.candidate.name),
            p=format_inr(p.candidate.price_paise),
            v=p.candidate.is_veg,
            t=tuple(p.labels),
        )
        for p in picks
    ]


def menu_block(items: Sequence[PromptItem]) -> str:
    lines = "\n".join(json.dumps(i.as_dict(), ensure_ascii=False) for i in items)
    return f"<menu_data>\n{lines}\n</menu_data>"


def constraints_payload(c: Constraints) -> dict[str, object]:
    return {
        "budget": format_inr(c.budget_paise),
        "diet": list(c.diet),
        "lunch_days": [DAY_NAMES[d] for d in c.lunch_days],
        "dinner_days": [DAY_NAMES[d] for d in c.dinner_days],
        "cuisines_like": list(c.cuisines_like),
        "cuisines_avoid": list(c.cuisines_avoid),
    }


def user_text(text: str, *, max_len: int = 500) -> str:
    """The user's own words, minimised and fenced."""
    return f"<user_text>\n{safe_name_block(scrub(text, max_len=max_len))}\n</user_text>"


def safe_name_block(text: str) -> str:
    return _CONTROL.sub(" ", text).replace("<", " ").replace(">", " ")
