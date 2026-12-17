"""Signed, single-use confirmation tokens (ADR 0011).

Format `cdt1.<payload_b64url>.<sig_b64url>`; sig = HMAC-SHA256(CONFIRMATION_TOKEN_SECRET,
"cdt1." + payload). The DB row (`ConfirmationToken`) holds only the binding hash and the
single-use / supersession state. Call `issue` and `verify_and_consume` inside the caller's
transaction. The token string is never logged or stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from core.errors import DomainError
from core.models import ConfirmationToken, User

PREFIX = "cdt1"
Reason = Literal["invalid", "expired", "used", "superseded", "mismatch"]


class ConfirmationInvalid(DomainError):  # noqa: N818 - contract problem name
    slug = "confirmation-invalid"
    status = 409
    title = "Confirmation invalid"
    default_detail = "Please review and confirm your order again."

    def __init__(self, reason: Reason) -> None:
        self.reason = reason
        super().__init__(extra={"reason": reason})


def _secret() -> bytes:
    secret = settings.CONFIRMATION_TOKEN_SECRET
    if not secret:
        raise ImproperlyConfigured("CONFIRMATION_TOKEN_SECRET must be set.")
    return str(secret).encode()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload_b64: str) -> str:
    return _b64(hmac.new(_secret(), f"{PREFIX}.{payload_b64}".encode(), hashlib.sha256).digest())


def binding_hash(binding: dict[str, Any]) -> str:
    canonical = json.dumps(binding, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def ttl() -> timedelta:
    return timedelta(seconds=settings.CONFIRMATION_TOKEN_TTL_SECONDS)


def issue(
    purpose: str,
    subject_id: uuid.UUID,
    user: User,
    binding: dict[str, Any],
    *,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Create a token and supersede earlier live ones for the same subject."""
    now = now or timezone.now()
    ConfirmationToken.objects.filter(
        purpose=purpose, subject_id=subject_id, consumed_at__isnull=True, superseded_at__isnull=True
    ).update(superseded_at=now)
    expires_at = now + ttl()
    bh = binding_hash(binding)
    row = ConfirmationToken.objects.create(
        user=user,
        purpose=purpose,
        subject_id=subject_id,
        binding_hash=bh,
        expires_at=expires_at,
        created_at=now,
    )
    payload = {
        "jti": str(row.pk),
        "pur": purpose,
        "sub": str(subject_id),
        "uid": str(user.pk),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "bh": bh,
    }
    payload_b64 = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    return f"{PREFIX}.{payload_b64}.{_sign(payload_b64)}", expires_at


def _decode(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise ConfirmationInvalid("invalid")
    if not hmac.compare_digest(_sign(parts[1]), parts[2]):
        raise ConfirmationInvalid("invalid")
    try:
        payload = json.loads(_unb64(parts[1]))
        uuid.UUID(payload["jti"])
    except (ValueError, KeyError, TypeError):
        raise ConfirmationInvalid("invalid") from None
    if not isinstance(payload, dict):
        raise ConfirmationInvalid("invalid")
    return payload


def verify_and_consume(
    token: str,
    purpose: str,
    subject_id: uuid.UUID,
    user: User,
    binding_now: dict[str, Any],
    *,
    now: datetime | None = None,
) -> None:
    """Raise ConfirmationInvalid(reason) unless the token is valid for exactly this binding;
    otherwise consume it atomically (single use)."""
    now = now or timezone.now()
    payload = _decode(token)
    if (
        payload.get("pur") != purpose
        or payload.get("sub") != str(subject_id)
        or payload.get("uid") != str(user.pk)
    ):
        raise ConfirmationInvalid("invalid")
    try:
        expires = int(payload["exp"])
    except (KeyError, TypeError, ValueError):
        raise ConfirmationInvalid("invalid") from None
    if now.timestamp() >= expires:
        raise ConfirmationInvalid("expired")
    bh = binding_hash(binding_now)
    if not hmac.compare_digest(str(payload.get("bh")), bh):
        raise ConfirmationInvalid("mismatch")
    updated = ConfirmationToken.objects.filter(
        pk=payload["jti"],
        user=user,
        purpose=purpose,
        subject_id=subject_id,
        binding_hash=bh,
        consumed_at__isnull=True,
        superseded_at__isnull=True,
        expires_at__gt=now,
    ).update(consumed_at=now)
    if updated == 1:
        return
    row = ConfirmationToken.objects.filter(pk=payload["jti"]).first()
    if row is None:
        raise ConfirmationInvalid("invalid")
    if row.consumed_at is not None:
        raise ConfirmationInvalid("used")
    if row.superseded_at is not None:
        raise ConfirmationInvalid("superseded")
    if row.expires_at <= now:
        raise ConfirmationInvalid("expired")
    raise ConfirmationInvalid("mismatch")


def food_binding(
    *,
    room_version: int,
    items_hash: str,
    to_pay_paise: int,
    payment_method: str,
    coupon_code: str,
    restaurant_id: str,
    address_id: str,
) -> dict[str, Any]:
    """The food_place binding (ADR 0011 point 3)."""
    return {
        "room_version": room_version,
        "items_hash": items_hash,
        "to_pay_paise": to_pay_paise,
        "payment_method": payment_method,
        "coupon_code": coupon_code,
        "restaurant_id": restaurant_id,
        "address_id": address_id,
    }
