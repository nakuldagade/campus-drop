"""DPDP export and retention for fest data (contract M3 section 4)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from django.utils import timezone

from fest.models import DineoutBooking, FestPass, FestPreorder, PreorderStatus, ScenesOrder

if TYPE_CHECKING:
    from core.models import User

AFTER_EVENT = timedelta(days=90)
CIPHERTEXT_TTL = timedelta(hours=24)


def export_for(user: User) -> dict[str, Any]:
    passes = FestPass.objects.filter(user=user).select_related("event")
    orders = (
        FestPreorder.objects.filter(user=user).select_related("vendor").prefetch_related("lines")
    )
    return {
        "passes": [
            {
                "event_slug": p.event.slug,
                "short_code": p.short_code,
                "issued_at": p.issued_at,
                "checked_in_at": p.checked_in_at,
                "revoked_at": p.revoked_at,
            }
            for p in passes
        ],
        "preorders": [
            {
                "vendor": o.vendor.name,
                "status": o.status,
                "total_paise": o.total_paise,
                "created_at": o.created_at,
                "collected_at": o.collected_at,
                "items": [f"{line.quantity} x {line.name}" for line in o.lines.all()],
            }
            for o in orders
        ],
        "dineout_bookings": [
            {
                "restaurant_name": b.restaurant_name,
                "status": b.status,
                "date": b.booking_date,
                "display_time": b.display_time,
                "guest_count": b.guest_count,
                "created_at": b.created_at,
            }
            for b in DineoutBooking.objects.filter(user=user)
        ],
        "scenes_orders": [
            {
                "event_title": s.event_title,
                "status": s.status,
                "show_time_ist": s.show_time_ist,
                "guest_count": s.guest_count,
                "amount_paise": s.amount_paise,
                "created_at": s.created_at,
            }
            for s in ScenesOrder.objects.filter(user=user)
        ],
    }


def purge_expired(now: datetime | None = None) -> dict[str, int]:
    now = now or timezone.now()
    old = (now - AFTER_EVENT).date()
    FestPreorder.objects.filter(
        status=PreorderStatus.COLLECTED, collected_at__lt=now - CIPHERTEXT_TTL
    ).update(pickup_code_ct=b"")
    return {
        "dineout_booking": DineoutBooking.objects.filter(expires_at__lt=now).delete()[0],
        "scenes_order": ScenesOrder.objects.filter(expires_at__lt=now).delete()[0],
        "fest_preorder": FestPreorder.objects.filter(slot__event__ends_on__lt=old).delete()[0],
        "fest_pass": FestPass.objects.filter(event__ends_on__lt=old).delete()[0],
    }
