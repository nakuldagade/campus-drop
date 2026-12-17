"""Money at the Swiggy boundary (contract M1 §1): Swiggy returns rupees (int, float or numeric
string); we use integer paise everywhere else (CLAUDE.md rule 5). `Decimal(str(value)) * 100`;
a non-integral paise result raises SwiggyClientError (which unit each field uses is to confirm
against live; the fake sends rupees)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import BeforeValidator

from swiggy.errors import SwiggyClientError

CART_CAP_PAISE = 100_000  # ₹1,000: our product rule, not a Swiggy limit (no cart-value limit)


def to_paise(value: Any) -> int:
    """Rupees → integer paise. Accepts int, float, Decimal or a numeric string like "₹1,249.50".

    Raises SwiggyClientError for anything else (bool, NaN, infinities, sub-paise amounts). It is not
    a ValueError, so inside a Pydantic model it propagates unchanged instead of becoming a
    validation error."""
    if isinstance(value, bool) or value is None:
        raise SwiggyClientError()
    if isinstance(value, str):
        value = value.replace("₹", "").replace(",", "").strip()
    try:
        rupees = Decimal(str(value))
    except InvalidOperation:
        raise SwiggyClientError() from None
    if not rupees.is_finite():
        raise SwiggyClientError()
    paise = rupees * 100
    if paise != paise.to_integral_value():
        raise SwiggyClientError()
    return int(paise)


def _optional_paise(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return to_paise(value)


Paise = Annotated[int, BeforeValidator(to_paise)]
OptionalPaise = Annotated[int | None, BeforeValidator(_optional_paise)]


def within_cap(to_pay_paise: int) -> bool:
    return 0 <= to_pay_paise <= CART_CAP_PAISE
