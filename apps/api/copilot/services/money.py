"""₹ formatting with Indian digit grouping (CLAUDE.md rule 5). Input is always integer paise."""

from __future__ import annotations


def _group_indian(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join([*parts, tail])


def format_inr(paise: int) -> str:
    """12345 → "₹123.45"; 120000 → "₹1,200"; 10000000 → "₹1,00,000"."""
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    body = _group_indian(rupees)
    return f"{sign}₹{body}.{rem:02d}" if rem else f"{sign}₹{body}"
