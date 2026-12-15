"""HMAC-SHA256(HASH_PEPPER, value) for identifiers in logs, audit rows and lookups.

One implementation only: this module re-exports `core.hashing` (see the note there).
"""

from __future__ import annotations

from core.hashing import constant_time_equal, hash_user_id, hmac_hex

__all__ = ["constant_time_equal", "hash_state", "hash_user_id", "hmac_hex"]


def hash_state(state: str) -> str:
    """Lookup key for an OAuth `state` value (the raw state is never stored)."""
    return hmac_hex(f"oauth-state:{state}")
