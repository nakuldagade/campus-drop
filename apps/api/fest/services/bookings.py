"""GET bookings/me: the caller's Dineout and Scenes bookings (drafts are not bookings)."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.utils import timezone

from fest.models import DineoutBooking, DineoutStatus, ScenesOrder, ScenesStatus
from fest.services import dineout

if TYPE_CHECKING:
    from core.models import User

LIMIT = 50
STALE_SENDING = timedelta(seconds=60)


def _unknown_dineout(user: User) -> list[DineoutBooking]:
    # A send that never finished (the request died) is unknown, never re-sent.
    DineoutBooking.objects.filter(
        user=user, status=DineoutStatus.PLACING, sent_at__lt=timezone.now() - STALE_SENDING
    ).update(status=DineoutStatus.UNKNOWN)
    rows = DineoutBooking.objects.filter(user=user, status=DineoutStatus.UNKNOWN)
    return list(rows.exclude(swiggy_order_id="")[:3])


def _listing(user: User) -> dict[str, Any]:
    tables = DineoutBooking.objects.filter(user=user).exclude(status=DineoutStatus.DRAFT)
    events = ScenesOrder.objects.filter(user=user).exclude(status=ScenesStatus.DRAFT)
    return {
        "dineout": [
            {
                "booking_ref": b.pk,
                "status": b.status,
                "restaurant_name": b.restaurant_name,
                "date": b.booking_date.isoformat(),
                "display_time": b.display_time,
                "guest_count": b.guest_count,
            }
            for b in tables.order_by("-created_at")[:LIMIT]
        ],
        "scenes": [
            {
                "order_ref": o.pk,
                "status": o.status,
                "event_title": o.event_title,
                "show_time_ist": o.show_time_ist,
                "guest_count": o.guest_count,
                "amount_paise": o.amount_paise,
            }
            for o in events.order_by("-created_at")[:LIMIT]
        ],
    }


async def mine(user: User) -> dict[str, Any]:
    for booking in await sync_to_async(_unknown_dineout)(user):
        await dineout.reconcile(user, booking)
    result: dict[str, Any] = await sync_to_async(_listing)(user)
    return result
