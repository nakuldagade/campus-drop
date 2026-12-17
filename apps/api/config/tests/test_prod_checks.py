from typing import Any

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured

from config.settings.checks import validate_production

GOOD: dict[str, Any] = {
    "SECRET_KEY": "s" * 40,
    "HASH_PEPPER": "p" * 32,
    "CONFIRMATION_TOKEN_SECRET": "c" * 32,
    "SWIGGY_OAUTH_REDIRECT_URI": "https://api.example.com/cb",
    "MCP_MODE": "live",
    "FERNET_KEYS": [Fernet.generate_key().decode()],
    "FEST_PASS_SIGNING_KEYS": ["k1:" + "A" * 43],
    "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "DEFAULT_FROM_EMAIL": "campus@example.com",
}


def test_good_config_passes() -> None:
    validate_production(GOOD)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("HASH_PEPPER", ""),
        ("HASH_PEPPER", "short"),
        ("CONFIRMATION_TOKEN_SECRET", ""),
        ("CONFIRMATION_TOKEN_SECRET", "x" * 31),
        ("SECRET_KEY", "x" * 31),
        ("SWIGGY_OAUTH_REDIRECT_URI", "http://api.example.com/cb"),
        ("MCP_MODE", "maybe"),
        ("FERNET_KEYS", []),
        ("FERNET_KEYS", ["not-a-fernet-key"]),
        ("FEST_PASS_SIGNING_KEYS", []),
        ("FEST_PASS_SIGNING_KEYS", ["k1:tooshort"]),
        ("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"),
        ("EMAIL_BACKEND", "django.core.mail.backends.locmem.EmailBackend"),
        ("DEFAULT_FROM_EMAIL", "noreply@localhost"),
    ],
)
def test_bad_config_fails_at_boot(name: str, value: Any) -> None:
    with pytest.raises(ImproperlyConfigured):
        validate_production({**GOOD, name: value})
