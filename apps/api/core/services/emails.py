"""Email normalisation and college-domain allowlist (ADR 0002)."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.errors import EmailDomainNotAllowed

MAX_EMAIL_LENGTH = 254


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


def is_valid_email(email: str) -> bool:
    if not email or len(email) > MAX_EMAIL_LENGTH or email.count("@") != 1:
        return False
    try:
        validate_email(email)
    except ValidationError:
        return False
    return True


def allowed_domains() -> frozenset[str]:
    return frozenset(d.strip().lower() for d in settings.COLLEGE_EMAIL_DOMAINS if d.strip())


def is_allowed_email(email: str) -> bool:
    """Exact, case-insensitive match of the part after the last '@'. Subdomains are rejected."""
    if "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1].strip().lower()
    return domain in allowed_domains()


def ensure_allowed(email: str) -> None:
    if not is_allowed_email(email):
        raise EmailDomainNotAllowed()
