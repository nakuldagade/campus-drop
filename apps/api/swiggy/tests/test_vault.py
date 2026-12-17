"""Vault (MultiFernet) encryption, rotation and failure handling; hashing helpers."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from pytest_django.fixtures import Settings as SettingsWrapper

from swiggy import hashing, vault


def test_roundtrip_and_ciphertext_is_not_plaintext() -> None:
    ct = vault.encrypt("secret-token-value")
    assert b"secret-token-value" not in ct
    assert vault.decrypt(ct) == "secret-token-value"
    assert vault.decrypt(memoryview(ct)) == "secret-token-value"


def test_rotation_keeps_old_ciphertext_readable_then_moves_to_new_key(
    settings: SettingsWrapper,
) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings.FERNET_KEYS = [old]
    ct_old = vault.encrypt("tok")
    settings.FERNET_KEYS = [new, old]  # newest first
    assert vault.decrypt(ct_old) == "tok"
    rotated = vault.rotate(ct_old)
    assert Fernet(new.encode()).decrypt(rotated) == b"tok"
    settings.FERNET_KEYS = [new]  # old key retired after rotation
    assert vault.decrypt(rotated) == "tok"
    with pytest.raises(vault.VaultError):
        vault.decrypt(ct_old)
    with pytest.raises(vault.VaultError):
        vault.rotate(ct_old)


def test_encrypt_uses_newest_key(settings: SettingsWrapper) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings.FERNET_KEYS = [new, old]
    assert Fernet(new.encode()).decrypt(vault.encrypt("x")) == b"x"


def test_missing_or_invalid_keys_refuse(settings: SettingsWrapper) -> None:
    settings.FERNET_KEYS = []
    with pytest.raises(ImproperlyConfigured):
        vault.encrypt("x")
    settings.FERNET_KEYS = ["not-a-key"]
    with pytest.raises(ImproperlyConfigured):
        vault.encrypt("x")


def test_hashing_is_hmac_with_pepper(settings: SettingsWrapper) -> None:
    a = hashing.hash_state("abc")
    assert len(a) == 64
    assert a != hashing.hmac_hex("abc")  # domain-separated
    settings.HASH_PEPPER = "other"
    assert hashing.hash_state("abc") != a
