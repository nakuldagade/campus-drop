"""Parse FEST_PASS_SIGNING_KEYS. Pure (no Django imports) so settings checks can use it."""

from __future__ import annotations

import base64
import binascii
import re

_KID = re.compile(r"^[A-Za-z0-9_-]{1,16}$")


def parse_signing_keys(entries: list[str]) -> list[tuple[str, bytes]]:
    """[(kid, 32-byte seed)], first is active. ValueError (without key material) if malformed."""
    keys: list[tuple[str, bytes]] = []
    for entry in entries:
        kid, _, seed_text = entry.strip().partition(":")
        try:
            seed = base64.urlsafe_b64decode(seed_text + "=" * (-len(seed_text) % 4))
        except (binascii.Error, ValueError):
            raise ValueError("malformed Fest signing key") from None
        if not _KID.match(kid) or len(seed) != 32 or any(k == kid for k, _ in keys):
            raise ValueError("malformed Fest signing key")
        keys.append((kid, seed))
    return keys
