"""Boot-time validation of production settings (ADR 0008). Pure functions so tests can call them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from cryptography.fernet import Fernet, MultiFernet
from django.core.exceptions import ImproperlyConfigured

from fest.services.keyformat import parse_signing_keys

if TYPE_CHECKING:
    from collections.abc import Mapping

MIN_SECRET_LEN = 32
BAD_EMAIL_BACKENDS = {
    "django.core.mail.backends.console.EmailBackend",
    "django.core.mail.backends.locmem.EmailBackend",
    "django.core.mail.backends.dummy.EmailBackend",
    "django.core.mail.backends.filebased.EmailBackend",
}
PLACEHOLDER_FROM = "noreply@localhost"


def validate_production(cfg: Mapping[str, Any]) -> None:
    for name in ("SECRET_KEY", "HASH_PEPPER", "CONFIRMATION_TOKEN_SECRET"):
        if len(cfg.get(name) or "") < MIN_SECRET_LEN:
            raise ImproperlyConfigured(f"{name} must be at least {MIN_SECRET_LEN} characters.")
    if not str(cfg.get("SWIGGY_OAUTH_REDIRECT_URI", "")).startswith("https://"):
        raise ImproperlyConfigured("SWIGGY_OAUTH_REDIRECT_URI must be HTTPS in production.")
    if cfg.get("MCP_MODE") not in {"fake", "live"}:
        raise ImproperlyConfigured("MCP_MODE must be 'fake' or 'live'.")
    keys = cfg.get("FERNET_KEYS") or []
    if not keys:
        raise ImproperlyConfigured("FERNET_KEYS must contain at least one key.")
    try:
        MultiFernet([Fernet(k) for k in keys])
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured("FERNET_KEYS contains a malformed Fernet key.") from exc
    try:
        keys_ok = bool(parse_signing_keys(cfg.get("FEST_PASS_SIGNING_KEYS") or []))
    except ValueError:
        keys_ok = False
    if not keys_ok:
        raise ImproperlyConfigured(
            "FEST_PASS_SIGNING_KEYS needs kid:base64url-32-byte-seed entries (fest_keygen)."
        )
    if cfg.get("EMAIL_BACKEND") in BAD_EMAIL_BACKENDS:
        raise ImproperlyConfigured("EMAIL_BACKEND must be a real transport (SMTP) in production.")
    if cfg.get("DEFAULT_FROM_EMAIL") == PLACEHOLDER_FROM:
        raise ImproperlyConfigured("DEFAULT_FROM_EMAIL must be set to a real sender in production.")
