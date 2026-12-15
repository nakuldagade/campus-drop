"""Token vault (ADR 0004 §7): MultiFernet over FERNET_KEYS, newest key first.

`encrypt` always uses the newest key; `decrypt` accepts any configured key; `rotate` re-encrypts
under the newest key. Retire an old key only after `manage.py rotate_fernet` has finished.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class VaultError(Exception):
    """Ciphertext could not be decrypted with any configured key (never carries data)."""


@lru_cache(maxsize=4)
def _build(keys: tuple[str, ...]) -> MultiFernet:
    if not keys:
        raise ImproperlyConfigured("FERNET_KEYS must contain at least one key.")
    try:
        return MultiFernet([Fernet(key.strip().encode()) for key in keys])
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured("FERNET_KEYS contains an invalid Fernet key.") from exc


def _fernet() -> MultiFernet:
    keys = tuple(k for k in settings.FERNET_KEYS if k and k.strip())
    return _build(keys)


def _as_bytes(ciphertext: bytes | memoryview) -> bytes:
    return bytes(ciphertext)


def encrypt(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode("utf-8"))


def decrypt(ciphertext: bytes | memoryview) -> str:
    try:
        return _fernet().decrypt(_as_bytes(ciphertext)).decode("utf-8")
    except InvalidToken as exc:
        raise VaultError("decrypt failed") from exc


def rotate(ciphertext: bytes | memoryview) -> bytes:
    try:
        return _fernet().rotate(_as_bytes(ciphertext))
    except InvalidToken as exc:
        raise VaultError("rotate failed") from exc
