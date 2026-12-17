"""Free-text minimisation (contract M2 section 5): emails, phone-like digit runs (7+ digits,
allowing spaces, dots and dashes between them) and @handles become "[removed]"."""

from __future__ import annotations

import re

REMOVED = "[removed]"
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HANDLE = re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{2,}")
_PHONE = re.compile(r"\+?\d(?:[\s.-]?\d){6,}")
MESSAGE_MAX = 600


def scrub(text: str, *, max_len: int = MESSAGE_MAX) -> str:
    out = _EMAIL.sub(REMOVED, text)
    out = _HANDLE.sub(REMOVED, out)
    out = _PHONE.sub(REMOVED, out)
    return out.strip()[:max_len]
