"""Dineout search, slots and confirm-gated FREE-deal booking (ADR 0022).

`book_table` is sent at most once per booking. An ambiguous outcome is never re-sent: without an
orderId it cannot be checked, so the booking stays `unknown`.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import structlog
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.errors import NotFound, ValidationProblem
from core.models import ConfirmationPurpose
from core.services import confirmation
from fest.errors import (
    AlreadyBooked,
    BookingInProgress,
    DineoutPaidDealUnsupported,
    DineoutSlotUnavailable,
)
from fest.models import DineoutBooking, DineoutStatus
from fest.services import common
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyError, SwiggyToolError
from swiggy.tools import dineout, ensure_tools, flows

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User

logger = structlog.get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
MAX_DAYS_AHEAD = 30
RETENTION = timedelta(days=30)
PAID_DEAL_NOTE = "Paid deals can be booked in the Swiggy app."
BOOKED_COPY = "Table booked. Show your booking in the Swiggy app at the restaurant."
UNKNOWN_COPY = "Check your bookings in the Swiggy app before trying again."


def _invalid(field: str, message: str) -> ValidationProblem:
    return ValidationProblem(errors=[{"loc": [field], "msg": message, "type": "value_error"}])


def _check_date(day: date) -> None:
    today = timezone.now().astimezone(IST).date()
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise _invalid("date", "Pick a date in the next 30 days.")


async def search(user: User, query: str, offset: int) -> dict[str, Any]:
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    found = await dineout.search_restaurants_dineout(
        SwiggyMcp(user.pk), query=query, latitude=lat, longitude=lng, limit=20, offset=offset
    )
    return {
        "restaurants": [
            {
                "id": r.id,
                "name": r.name,
                "cuisines": r.cuisines,
                "rating_text": r.rating_text,
                "cost_for_two_text": r.cost_for_two_text,
                "distance_text": r.distance_text,
                "offers": [o.title for o in r.offers if o.title],
            }
            for r in found.restaurants
        ],
        "next_offset": found.next_offset,
        "powered_by_swiggy": True,
    }


def _is_free(deal: dineout.Deal) -> bool:
    return deal.is_free and not deal.booking_price_paise


async def slots(user: User, restaurant_id: str, day: date) -> dict[str, Any]:
    _check_date(day)
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    details = await dineout.get_restaurant_details(
        mcp, restaurant_id=restaurant_id, latitude=lat, longitude=lng
    )
    found = await dineout.get_available_slots(
        mcp, restaurant_id=restaurant_id, date=day.isoformat(), latitude=lat, longitude=lng
    )
    days: dict[str, list[dict[str, Any]]] = {}
    for slot in found.slots:
        if not slot.deals:
            continue
        when = datetime.fromtimestamp(slot.reservation_time, IST)
        days.setdefault(slot.date_str or when.date().isoformat(), []).append(
            {
                "slot_id": str(slot.deals[0].slot_id),
                "reservation_time": slot.reservation_time,
                "display_time": slot.display_time or when.strftime("%H:%M"),
                "group": slot.slot_group_name,
                "deals": [
                    {
                        "item_id": d.item_id,
                        "title": d.title or "Deal",
                        "is_free": _is_free(d),
                        "booking_price_paise": d.booking_price_paise or 0,
                        "bookable_here": _is_free(d),
                    }
                    for d in slot.deals
                ],
            }
        )
    return {
        "restaurant": {"id": details.id, "name": details.name},
        "days": [{"date": d, "slots": rows} for d, rows in sorted(days.items())],
        "paid_deal_note": PAID_DEAL_NOTE,
        "powered_by_swiggy": True,
    }


def _refuse_duplicate(
    user: User, restaurant_id: str, reservation_time: int, exclude: UUID | None = None
) -> None:
    """A table that may already be booked (in flight, confirmed or unknown) is never re-sent."""
    found = DineoutBooking.objects.filter(
        user=user,
        restaurant_id=restaurant_id,
        reservation_time=reservation_time,
        status__in=[DineoutStatus.PLACING, DineoutStatus.CONFIRMED, DineoutStatus.UNKNOWN],
    )
    if exclude is not None:
        found = found.exclude(pk=exclude)
    other = found.first()
    if other is None:
        return
    error = AlreadyBooked if other.status == DineoutStatus.CONFIRMED else BookingInProgress
    raise error(extra={"booking_id": str(other.pk)})


def _binding(booking: DineoutBooking) -> dict[str, Any]:
    return {
        "restaurant_id": booking.restaurant_id,
        "slot_id": booking.slot_id,
        "item_id": booking.item_id,
        "reservation_time": booking.reservation_time,
        "guest_count": booking.guest_count,
        "price_paise": 0,
    }


def _draft(user: User, **fields: Any) -> tuple[DineoutBooking, str, datetime]:
    with transaction.atomic():
        _refuse_duplicate(user, fields["restaurant_id"], fields["reservation_time"])
        booking = DineoutBooking.objects.create(user=user, **fields)
        token, expires_at = confirmation.issue(
            ConfirmationPurpose.DINEOUT_BOOK, booking.pk, user, _binding(booking)
        )
    return booking, token, expires_at


async def confirm(
    user: User,
    *,
    restaurant_id: str,
    slot_id: str,
    item_id: str,
    reservation_time: int,
    guest_count: int,
) -> dict[str, Any]:
    """Re-read the slots, verify the deal is still offered and free, then issue the token."""
    if guest_count > settings.DINEOUT_MAX_GUESTS:
        raise _invalid("guest_count", "Too many guests.")
    try:
        day = datetime.fromtimestamp(reservation_time, IST).date()
    except (OverflowError, OSError, ValueError):
        raise _invalid("reservation_time", "Invalid time.") from None
    _check_date(day)
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    found = await dineout.get_available_slots(
        mcp, restaurant_id=restaurant_id, date=day.isoformat(), latitude=lat, longitude=lng
    )
    match = next(
        (
            (slot, deal)
            for slot in found.slots
            if slot.reservation_time == reservation_time
            for deal in slot.deals
            if str(deal.slot_id) == slot_id and deal.item_id == item_id
        ),
        None,
    )
    if match is None:
        raise DineoutSlotUnavailable()
    slot, deal = match
    if not _is_free(deal):
        raise DineoutPaidDealUnsupported()
    details = await dineout.get_restaurant_details(
        mcp, restaurant_id=restaurant_id, latitude=lat, longitude=lng
    )
    display = slot.display_time or datetime.fromtimestamp(reservation_time, IST).strftime("%H:%M")
    booking, token, expires_at = await sync_to_async(_draft)(
        user,
        restaurant_id=restaurant_id,
        restaurant_name=details.name[:200],
        slot_id=slot_id,
        item_id=item_id,
        reservation_time=reservation_time,
        display_time=display[:32],
        booking_date=day,
        guest_count=guest_count,
        expires_at=datetime.combine(day, time.max, tzinfo=IST) + RETENTION,
    )
    return {
        "confirmation_token": token,
        "expires_at": expires_at,
        "booking_ref": booking.pk,
        "summary": {
            "restaurant_name": booking.restaurant_name,
            "date": day.isoformat(),
            "display_time": booking.display_time,
            "guest_count": guest_count,
            "deal_title": deal.title or "Table booking",
            "price_paise": 0,
        },
    }


def _begin(user: User, booking_ref: UUID, token: str) -> DineoutBooking:
    try:
        with transaction.atomic():
            common.lock_user(user)
            booking = (
                DineoutBooking.objects.select_for_update().filter(pk=booking_ref, user=user).first()
            )
            if booking is None:
                raise NotFound()
            extra = {"booking_id": str(booking.pk)}
            if booking.status in {DineoutStatus.PLACING, DineoutStatus.UNKNOWN}:
                raise BookingInProgress(extra=extra)
            if booking.status == DineoutStatus.CONFIRMED:
                raise AlreadyBooked(extra=extra)
            if booking.status != DineoutStatus.DRAFT:
                raise confirmation.ConfirmationInvalid("used")
            _refuse_duplicate(
                user, booking.restaurant_id, booking.reservation_time, exclude=booking.pk
            )
            confirmation.verify_and_consume(
                token, ConfirmationPurpose.DINEOUT_BOOK, booking.pk, user, _binding(booking)
            )
            booking.status = DineoutStatus.PLACING
            booking.send_count += 1
            booking.sent_at = timezone.now()
            booking.save(update_fields=["status", "send_count", "sent_at", "updated_at"])
    except IntegrityError:
        raise AlreadyBooked() from None
    return booking


def _finish(booking_id: UUID, expected: str, status: str, order_id: str = "") -> None:
    """Move from `expected` to `status` once; a concurrent mover wins silently."""
    fields: dict[str, Any] = {"status": status, "updated_at": timezone.now()}
    if order_id:
        fields["swiggy_order_id"] = order_id[:64]
    DineoutBooking.objects.filter(pk=booking_id, status=expected).update(**fields)


async def _lookup(mcp: SwiggyMcp, order_id: str) -> str | None:
    """The booking's status from get_booking_status, or None if it can't be told."""
    try:
        found = await dineout.get_booking_status(mcp, order_id=order_id)
    except SwiggyError as exc:
        logger.warning("dineout.lookup_failed", error_class=type(exc).__name__)
        return None
    if found.state in {"confirmed", "completed"}:
        return DineoutStatus.CONFIRMED
    if found.state == "cancelled":
        return DineoutStatus.CANCELLED
    if found.state in {"failed", "rejected"}:
        return DineoutStatus.FAILED
    return None


async def _send(mcp: SwiggyMcp, booking: DineoutBooking, lat: float, lng: float) -> None:
    finish = sync_to_async(_finish)
    try:
        result = await dineout.book_table(
            mcp,
            restaurant_id=booking.restaurant_id,
            slot_id=int(booking.slot_id),
            item_id=booking.item_id,
            reservation_time=booking.reservation_time,
            guest_count=booking.guest_count,
            latitude=lat,
            longitude=lng,
        )
    except Exception as exc:
        if isinstance(exc, SwiggyError) and not flows.is_ambiguous_failure(exc):
            await finish(booking.pk, DineoutStatus.PLACING, DineoutStatus.FAILED)
            raise
        logger.warning("dineout.booking_unknown", error_class=type(exc).__name__)
        await finish(booking.pk, DineoutStatus.PLACING, DineoutStatus.UNKNOWN)
        return
    order_id = result.order_id or ""
    if str(getattr(result, "status", "") or "").upper() in {"FAILED", "REJECTED", "CANCELLED"}:
        await finish(booking.pk, DineoutStatus.PLACING, DineoutStatus.FAILED, order_id)
        return
    looked_up = await _lookup(mcp, order_id) if order_id else None
    status = looked_up or (
        DineoutStatus.CONFIRMED if result.outcome == "confirmed" else DineoutStatus.UNKNOWN
    )
    await finish(booking.pk, DineoutStatus.PLACING, status, order_id)


def _result(booking_ref: UUID) -> tuple[int, dict[str, Any]]:
    booking = DineoutBooking.objects.get(pk=booking_ref)
    confirmed = booking.status == DineoutStatus.CONFIRMED
    return 201 if confirmed else 202, {
        "booking_ref": booking.pk,
        "status": booking.status,
        "restaurant_name": booking.restaurant_name,
        "display_time": booking.display_time,
        "guest_count": booking.guest_count,
        "message": BOOKED_COPY if confirmed else UNKNOWN_COPY,
        "powered_by_swiggy": True,
    }


async def book(user: User, booking_ref: UUID, token: str) -> tuple[int, dict[str, Any]]:
    """201 confirmed, 202 unknown."""
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    await mcp.grant()  # fail before the token is consumed
    await ensure_tools(mcp, dineout.SERVER, [dineout.BOOK_TABLE.name, dineout.BOOKING_STATUS.name])
    booking = await sync_to_async(_begin)(user, booking_ref, token)
    await _send(mcp, booking, lat, lng)
    result: tuple[int, dict[str, Any]] = await sync_to_async(_result)(booking_ref)
    if result[1]["status"] in {DineoutStatus.FAILED, DineoutStatus.CANCELLED}:
        raise SwiggyToolError(None)
    return result


async def reconcile(user: User, booking: DineoutBooking) -> None:
    """Look up (never re-send) an unknown booking that has an orderId, at most once per 10 s."""
    if not booking.swiggy_order_id:
        return
    if not await cache.aadd(f"dineout-lookup:{booking.pk}", 1, 10):
        return
    status = await _lookup(SwiggyMcp(user.pk), booking.swiggy_order_id)
    if status:
        await sync_to_async(_finish)(booking.pk, DineoutStatus.UNKNOWN, status)
