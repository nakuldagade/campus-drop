"""Bill split in integer paise (ADR 0017): items subtotal plus an equal share of the extras."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

EQUAL = "items_plus_equal_extras"
PROPORTIONAL = "proportional_fallback"


@dataclass(frozen=True)
class CartItemFigure:
    menu_item_id: str
    subtotal_paise: int


@dataclass(frozen=True)
class Share:
    member_id: str
    items_subtotal_paise: int
    extras_share_signed_paise: int
    amount_due_paise: int


def largest_remainder(
    total: int, weights: Sequence[tuple[str, int]], host_id: str
) -> dict[str, int]:
    """Split `total` (>= 0) in proportion to the weights. Leftover paise go to the largest
    fractional parts; ties go to the host first, then by member id. Zero weights all round →
    equal split with the remainder to the host."""
    whole = sum(w for _, w in weights)
    if whole == 0:
        base = total // len(weights)
        out = {m: base for m, _ in weights}
        out[host_id] += total - base * len(weights)
        return out
    out = {m: total * w // whole for m, w in weights}
    order = sorted(weights, key=lambda mw: (-(total * mw[1] % whole), mw[0] != host_id, mw[0]))
    for member, _ in order[: total - sum(out.values())]:
        out[member] += 1
    return out


def compute_split(
    items: Sequence[CartItemFigure],
    quantities: dict[str, dict[str, int]],
    to_pay_paise: int,
    host_id: str,
) -> tuple[list[Share], str]:
    """`quantities` is member_id -> {menu_item_id: quantity}. The host is always included; other
    members only when they ordered something. Returns (shares, rule). Σ amount_due == to_pay and
    no share is negative."""
    members = sorted(
        {m for m, q in quantities.items() if q} | {host_id}, key=lambda m: (m != host_id, m)
    )
    subtotal = dict.fromkeys(members, 0)
    for item in items:
        weights = [
            (m, quantities[m][item.menu_item_id])
            for m in members
            if quantities.get(m, {}).get(item.menu_item_id)
        ]
        # An item nobody claims (never expected) is the host's.
        weights = weights or [(host_id, 1)]
        holder = host_id if any(m == host_id for m, _ in weights) else weights[0][0]
        for member, amount in largest_remainder(item.subtotal_paise, weights, holder).items():
            subtotal[member] += amount
    extras = to_pay_paise - sum(subtotal.values())
    base = extras // len(members)
    share_extras = dict.fromkeys(members, base)
    share_extras[host_id] += extras - base * len(members)
    rule = EQUAL
    amounts = {m: subtotal[m] + share_extras[m] for m in members}
    if any(a < 0 for a in amounts.values()):
        rule = PROPORTIONAL
        amounts = largest_remainder(to_pay_paise, [(m, subtotal[m]) for m in members], host_id)
    return [Share(m, subtotal[m], amounts[m] - subtotal[m], amounts[m]) for m in members], rule
