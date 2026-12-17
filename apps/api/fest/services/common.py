"""Shared by the Swiggy-backed booking services (ADR 0022). Campus coordinates only."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction

from core.models import User
from drop.errors import ProfileIncomplete

if TYPE_CHECKING:
    from uuid import UUID


def campus_location(user_id: UUID) -> tuple[float, float]:
    """The caller's campus, never the caller's own location."""
    user = User.objects.select_related("section__campus").get(pk=user_id)
    campus = user.section.campus if user.section else None
    if campus is None or campus.latitude is None or campus.longitude is None:
        raise ProfileIncomplete("Set your section so we know your campus.")
    return float(campus.latitude), float(campus.longitude)


def lock_user(user: User) -> None:
    """Serialise one user's booking attempts (call inside a transaction)."""
    assert transaction.get_connection().in_atomic_block  # noqa: S101
    User.objects.select_for_update().get(pk=user.pk)
