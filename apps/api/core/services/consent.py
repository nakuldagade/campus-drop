"""Consent state. Rows are append-only; the latest per purpose is current."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.conf import settings

from core.models import Consent, ConsentPurpose, User

if TYPE_CHECKING:
    from datetime import datetime


@dataclass(frozen=True)
class ConsentState:
    granted: bool
    version: str
    updated_at: datetime


def current_state(user: User, purpose: str) -> ConsentState:
    row = Consent.objects.filter(user=user, purpose=purpose).order_by("-created_at").first()
    if row is None:
        return ConsentState(
            granted=purpose == ConsentPurpose.ESSENTIAL,
            version=settings.CONSENT_VERSION,
            updated_at=user.created_at,
        )
    return ConsentState(row.granted, row.version, row.created_at)


def set_analytics(user: User, granted: bool) -> bool:
    """Append a consent row only when the value changes. Returns True if a row was written."""
    if current_state(user, ConsentPurpose.ANALYTICS).granted == granted:
        return False
    Consent.objects.create(
        user=user,
        purpose=ConsentPurpose.ANALYTICS,
        granted=granted,
        version=settings.CONSENT_VERSION,
    )
    return True
