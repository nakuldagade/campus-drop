"""Ed25519 signing and verification for QR passes (ADR 0020).

Token: `CDP1.<payload_b64url>.<sig_b64url>`, signed over the ASCII bytes `CDP1.<payload_b64url>`.
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from fest.services.keyformat import parse_signing_keys

PREFIX = "CDP1"


class BadToken(Exception):  # noqa: N818
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _keys() -> list[tuple[str, Ed25519PrivateKey]]:
    parsed = parse_signing_keys(settings.FEST_PASS_SIGNING_KEYS)
    if not parsed:
        raise ImproperlyConfigured("Set FEST_PASS_SIGNING_KEYS (manage.py fest_keygen).")
    return [(kid, Ed25519PrivateKey.from_private_bytes(seed)) for kid, seed in parsed]


def active_kid() -> str:
    return _keys()[0][0]


def public_keys() -> list[dict[str, str]]:
    return [
        {"kid": kid, "alg": "Ed25519", "public_key_b64url": b64(k.public_key().public_bytes_raw())}
        for kid, k in _keys()
    ]


def sign(payload: dict[str, Any]) -> str:
    """Sign with the active key; its kid goes into the payload."""
    kid, key = _keys()[0]
    text = json.dumps(
        {**payload, "k": kid}, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    body = b64(text.encode())
    return f"{PREFIX}.{body}.{b64(key.sign(f'{PREFIX}.{body}'.encode('ascii')))}"


def verify(token: str) -> dict[str, Any]:
    """The payload of a correctly signed token, else BadToken. Validity dates are the caller's."""
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX or not token.isascii():
        raise BadToken("bad_signature")
    try:
        payload = json.loads(unb64(parts[1]))
        signature = unb64(parts[2])
        kid = str(payload["k"])
    except (binascii.Error, ValueError, KeyError, TypeError):
        raise BadToken("bad_signature") from None
    key = dict(_keys()).get(kid)
    if key is None:
        raise BadToken("unknown_key")
    try:
        key.public_key().verify(signature, f"{PREFIX}.{parts[1]}".encode("ascii"))
    except InvalidSignature:
        raise BadToken("bad_signature") from None
    result: dict[str, Any] = payload
    return result
