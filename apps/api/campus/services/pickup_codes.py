"""Pickup codes (ADR 0018): 4 digits, HMAC-hashed per scope, Fernet for member display.

Shared by drop orders (scope "drop:<id>") and, in M3, fest pre-orders ("fest-slot:<id>").
Uniqueness among live orders is enforced by the caller's partial unique index.
"""

from __future__ import annotations

import secrets

from core.hashing import hmac_hex
from swiggy import vault

WEAK_CODES = frozenset({"0000", "1234"})


def is_weak(code: str) -> bool:
    return code in WEAK_CODES or len(set(code)) == 1


def generate(rand_below: object = None) -> str:
    """A random 4-digit code, skipping weak ones. `rand_below(n)` is injectable for tests."""
    pick = rand_below if callable(rand_below) else secrets.randbelow
    while True:
        code = f"{pick(10000):04d}"
        if not is_weak(code):
            return code


def code_hash(scope: str, code: str) -> str:
    return hmac_hex(f"{scope}:{code}")


def encrypt(code: str) -> bytes:
    return vault.encrypt(code)


def decrypt(ciphertext: bytes | memoryview) -> str:
    return vault.decrypt(ciphertext)
