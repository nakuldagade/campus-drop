"""HMAC-SHA256 hashing with HASH_PEPPER for identifiers kept in logs, audit rows and OTP tables.

NOTE: swiggy/hashing.py (mcp-integration-engineer) should re-export from here, or vice versa,
so there is exactly one implementation.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING

from django.conf import settings

if TYPE_CHECKING:
    from uuid import UUID


def hmac_hex(value: str) -> str:
    """64-char hex HMAC-SHA256 of `value` keyed with HASH_PEPPER."""
    return hmac.new(settings.HASH_PEPPER.encode(), value.encode(), hashlib.sha256).hexdigest()


def hash_user_id(user_id: UUID | str) -> str:
    return hmac_hex(str(user_id))


def hash_email(email: str) -> str:
    return hmac_hex(email.strip().lower())


def constant_time_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
