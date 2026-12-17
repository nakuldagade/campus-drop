"""Explanation post-check (ADR 0019): no unknown amounts, no nutrition claims, no links.

Every number with ₹ / Rs / INR / rupees around it, and every bare number ≥ 10, must equal a price,
the total, the budget or the remaining amount of this plan (in rupees). Otherwise the text is
rejected and the caller uses the template.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

MAX_LEN = 600
_NUM = r"\d[\d,]*(?:\.\d+)?"
_CURRENCY_BEFORE = re.compile(rf"(?:₹|\brs\.?|\binr)\s*({_NUM})", re.IGNORECASE)
_CURRENCY_AFTER = re.compile(rf"({_NUM})\s*(?:/-|rupees?\b|rs\b|inr\b)", re.IGNORECASE)
_BARE = re.compile(rf"(?<![\w.]){_NUM}")
_NUTRITION = re.compile(
    r"calori|kcal|\bcals?\b|\bgrams?\b|\bgms?\b|\d+\s?g\b|\d+\s?mg\b|protein\s*:?\s*\d|"
    r"\bmacros?\b|\bcarbs?\b|\bcarbohydrates?\b|\bfat\b|\bsodium\b|\bcholesterol\b",
    re.IGNORECASE,
)
_LINK = re.compile(r"https?://|www\.|<[a-z/]", re.IGNORECASE)


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    reason: str = ""


def _value(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:  # pragma: no cover - regex guarantees digits
        return None


def allowed_rupees(amounts_paise: Iterable[int]) -> set[Decimal]:
    return {Decimal(a) / 100 for a in amounts_paise}


def check(text: str, allowed_paise: Iterable[int], *, counts: Iterable[int] = ()) -> CheckResult:
    """`counts` are plain numbers allowed bare (e.g. the number of meals), never as amounts."""
    for failed, reason in (
        (not text.strip(), "empty"),
        (len(text) > MAX_LEN, "too_long"),
        (bool(_NUTRITION.search(text)), "nutrition_claim"),
        (bool(_LINK.search(text)), "link_or_markup"),
    ):
        if failed:
            return CheckResult(False, reason)
    allowed = allowed_rupees(allowed_paise)
    bare_ok = {Decimal(n) for n in counts}
    for pattern in (_CURRENCY_BEFORE, _CURRENCY_AFTER):
        for match in pattern.finditer(text):
            value = _value(match.group(1))
            if value is None or value not in allowed:
                return CheckResult(False, "unknown_amount")
    for match in _BARE.finditer(text):
        value = _value(match.group(0))
        if value is not None and value >= 10 and value not in allowed | bare_ok:
            return CheckResult(False, "unknown_number")
    return CheckResult(True)
