"""Scenes discovery and confirm-gated booking (ADRs 0016, 0022). Prepaid only: FREE or UPI.

`place_event_order` is sent at most once per order. An ambiguous outcome is never re-sent: it is
looked up by orderId if Swiggy gave one, otherwise the order stays `unknown`.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.errors import NotFound, ValidationProblem
from core.models import ConfirmationPurpose
from core.services import confirmation
from drop.errors import PaymentNotPending, PriceChanged
from drop.services.urls import allowed_url
from fest.errors import AlreadyBooked, BookingInProgress, ScenesCheckoutUnavailable
from fest.models import ScenesOrder, ScenesStatus
from fest.services import common
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyError, SwiggyToolError, SwiggyUpstreamError
from swiggy.tools import ensure_tools, flows, payments, scenes

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User

logger = structlog.get_logger(__name__)

RETENTION = timedelta(days=30)
STALE_SENDING = timedelta(seconds=60)
LOOKUP_EVERY = timedelta(seconds=10)
UNRESOLVED_RECHECK = timedelta(seconds=30)
UNKNOWN_COPY = "Check your bookings in the Swiggy app before trying again."
CONFIRMED_COPY = "Booking confirmed. Show it in the Swiggy app at the venue."
PAY_COPY = "Complete the UPI payment to confirm your booking."
CONFIRMED_WORDS = frozenset({"CONFIRMED", "BOOKED", "SUCCESS"})
REJECTED_WORDS = frozenset({"FAILED", "REJECTED", "CANCELLED"})
BLOCKING = (ScenesStatus.PLACING, ScenesStatus.PENDING_PAYMENT, ScenesStatus.UNKNOWN)
DUPLICATES = (*BLOCKING, ScenesStatus.CONFIRMED)  # a confirmed show is never booked twice
PAYMENT_MESSAGES = {
    "pending": "Waiting for your UPI payment.",
    "paid": "Payment received. Booking confirmed.",
    "failed": "Payment failed. Nothing was booked. You can try again.",
    "refund_initiated": "Payment refunded by Swiggy. Nothing was booked.",
    "cancelled": "Booking cancelled. If you paid, Swiggy will refund you.",
    "unresolved": "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice.",
}
# upstream payment state -> (order status, payment state)
CLOSED = {
    "paid": (ScenesStatus.CONFIRMED, "paid"),
    "failed": (ScenesStatus.FAILED, "failed"),
    "cart_changed": (ScenesStatus.FAILED, "failed"),
    "refund_initiated": (ScenesStatus.REFUND_INITIATED, "refund_initiated"),
    "cancelled": (ScenesStatus.CANCELLED, "cancelled"),
}
_BOOKING_STATES = {
    "confirmed": "paid",
    "completed": "paid",
    "failed": "failed",
    "cancelled": "cancelled",
    "refund_initiated": "refund_initiated",
}


# ------------------------------------------------------------------------------ discovery
def _card(card: scenes.EventCard) -> dict[str, Any]:
    return {
        "id": card.event_id,
        "title": card.name or "Event",
        "category": (card.model_extra or {}).get("category"),
        "venue_name": card.venue_name,
        "date_text": card.date_text,
        "price_text": None if card.price_text is None else str(card.price_text),
    }


def _chip(chip: dict[str, Any]) -> dict[str, str] | None:
    key = chip.get("id") or chip.get("collectionIdentifier")
    name = chip.get("label") or chip.get("name") or chip.get("title")
    return {"id": str(key), "name": str(name)} if key and name else None


async def nearby(user: User, query: str | None, collection: str | None) -> dict[str, Any]:
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    chips: list[dict[str, str]] = []
    if query:
        found = await scenes.search_events(mcp, query=query, latitude=lat, longitude=lng)
        source, cards = "search", found.events[:4]
    elif collection:
        listed = await scenes.get_events_collection(
            mcp, collection_identifier=collection, latitude=lat, longitude=lng
        )
        source, cards = "collection", listed.events
    else:
        discovered = await scenes.discover_events(mcp, latitude=lat, longitude=lng)
        source, cards = "discover", discovered.events
        chips = [c for c in map(_chip, discovered.collection_chips) if c]
    return {
        "source": source,
        "events": [_card(c) for c in cards],
        "collections": chips,
        "powered_by_swiggy": True,
    }


async def _listing(
    mcp: SwiggyMcp, event_id: str, lat: float, lng: float
) -> tuple[scenes.EventCard, str, list[scenes.Show]]:
    details = await scenes.get_event_details(mcp, event_id=event_id, latitude=lat, longitude=lng)
    listing = await scenes.list_event_shows(
        mcp, event_id=event_id, venue_id=details.venue_id, latitude=lat, longitude=lng
    )
    shows = [s for s in listing.shows if s.on_sale]
    venue_id = details.venue_id or next((s.venue_id for s in shows if s.venue_id), None) or ""
    return details, venue_id, shows


async def event(user: User, event_id: str) -> dict[str, Any]:
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    details, venue_id, shows = await _listing(SwiggyMcp(user.pk), event_id, lat, lng)
    return {
        "event": {
            "id": details.event_id,
            "title": details.name or "Event",
            "venue_name": details.venue_name,
            "description": (details.model_extra or {}).get("description"),
        },
        "venue_id": venue_id,
        "shows": [
            {
                "show_id": s.id,
                "show_time_ist": s.show_time_ist or "",
                "show_time": str(s.show_time_unix),
                "tickets": [
                    {
                        "ticket_id": t.id,
                        "name": t.name or "Ticket",
                        "price_paise": t.price_paise,
                        "available": t.available,
                    }
                    for t in s.tickets
                    if t.price_paise is not None
                ],
            }
            for s in shows
        ],
        "powered_by_swiggy": True,
    }


# ------------------------------------------------------------------------------ cart and confirm
def _refuse_duplicate(user: User, show_id: str, exclude: UUID | None = None) -> None:
    """A show that may already be booked (in flight, unpaid or unknown) is never sent again."""
    found = ScenesOrder.objects.filter(user=user, show_id=show_id, status__in=DUPLICATES)
    if exclude is not None:
        found = found.exclude(pk=exclude)
    other = found.first()
    if other is None:
        return
    booked = other.status in (ScenesStatus.PENDING_PAYMENT, ScenesStatus.CONFIRMED)
    error = AlreadyBooked if booked else BookingInProgress
    raise error(extra={"booking_id": str(other.pk)})


def _summary(order: ScenesOrder) -> dict[str, Any]:
    return {
        "event_title": order.event_title,
        "show_time_ist": order.show_time_ist,
        "ticket_name": order.ticket_name,
        "guest_count": order.guest_count,
    }


async def cart(
    user: User,
    *,
    event_id: str,
    venue_id: str,
    show_id: str,
    ticket_id: str,
    show_time: str,
    guest_count: int,
) -> dict[str, Any]:
    if guest_count > settings.SCENES_MAX_GUESTS:
        raise ValidationProblem(
            errors=[{"loc": ["body", "guest_count"], "msg": "Too many guests", "type": "value"}]
        )
    await sync_to_async(_refuse_duplicate)(user, show_id)
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    details, _, shows = await _listing(mcp, event_id, lat, lng)
    show = next((s for s in shows if s.id == show_id and str(s.show_time_unix) == show_time), None)
    ticket = next((t for t in show.tickets if t.id == ticket_id), None) if show else None
    if show is None or ticket is None:
        raise ScenesCheckoutUnavailable("That show or ticket is no longer listed.")
    created = await scenes.create_event_cart(
        mcp,
        venue_id=venue_id,
        show=show,
        ticket_id=ticket_id,
        guest_count=guest_count,
        latitude=lat,
        longitude=lng,
    )
    mode = created.checkout_mode if created.checkout_mode in {"FREE", "UPI"} else "UNAVAILABLE"
    if created.total_amount is None:
        if mode != "UNAVAILABLE":
            raise SwiggyUpstreamError()
        amount = 0
    else:
        amount = created.total_amount.paise
    if mode == "FREE" and amount != 0:
        mode = "UNAVAILABLE"
    options = None
    if mode == "UPI":
        offered = await scenes.get_payment_options(mcp, cart_key=created.cart_key)
        options = {"upi": offered.upi_qr_available}
    order = await ScenesOrder.objects.acreate(
        user=user,
        event_id=event_id,
        event_title=(details.name or "Event")[:200],
        venue_id=venue_id,
        show_id=show_id,
        ticket_id=ticket_id,
        ticket_name=(ticket.name or "Ticket")[:120],
        show_time=show_time,
        show_time_ist=(show.show_time_ist or "")[:40],
        guest_count=guest_count,
        cart_key="" if mode == "UNAVAILABLE" else created.cart_key,
        checkout_mode=mode,
        amount_paise=amount,
        expires_at=timezone.now() + RETENTION,
    )
    return {
        "order_ref": order.pk,
        "checkout_mode": mode,
        "amount_paise": amount,
        "summary": _summary(order),
        "payment_options": options,
        "powered_by_swiggy": True,
    }


def _binding(order: ScenesOrder) -> dict[str, Any]:
    return {
        "cart": hashlib.sha256(order.cart_key.encode()).hexdigest(),
        "show_id": order.show_id,
        "ticket_id": order.ticket_id,
        "show_time": order.show_time,
        "guest_count": order.guest_count,
        "amount_paise": order.amount_paise,
        "payment_method": order.checkout_mode,
    }


def _locked(user: User, order_ref: UUID) -> ScenesOrder:
    order = ScenesOrder.objects.select_for_update().filter(pk=order_ref, user=user).first()
    if order is None:
        raise NotFound()
    return order


def _require_draft(order: ScenesOrder) -> None:
    extra = {"booking_id": str(order.pk)}
    if order.status in {ScenesStatus.PLACING, ScenesStatus.UNKNOWN}:
        raise BookingInProgress(extra=extra)
    if order.status in {ScenesStatus.PENDING_PAYMENT, ScenesStatus.CONFIRMED}:
        raise AlreadyBooked(extra=extra)
    if order.status != ScenesStatus.DRAFT:
        raise confirmation.ConfirmationInvalid("used")
    if order.checkout_mode == "UNAVAILABLE":
        raise ScenesCheckoutUnavailable()


def confirm(user: User, order_ref: UUID, expected_amount_paise: int) -> dict[str, Any]:
    with transaction.atomic():
        order = _locked(user, order_ref)
        _require_draft(order)
        if expected_amount_paise != order.amount_paise:
            raise PriceChanged()
        token, expires_at = confirmation.issue(
            ConfirmationPurpose.SCENES_ORDER, order.pk, user, _binding(order)
        )
    return {
        "confirmation_token": token,
        "expires_at": expires_at,
        "summary": {
            **_summary(order),
            "amount_paise": order.amount_paise,
            "payment_method": order.checkout_mode,
        },
    }


# ------------------------------------------------------------------------------ placement
def _begin(user: User, order_ref: UUID, token: str) -> ScenesOrder:
    with transaction.atomic():
        common.lock_user(user)
        order = _locked(user, order_ref)
        _require_draft(order)
        _refuse_duplicate(user, order.show_id, exclude=order.pk)
        confirmation.verify_and_consume(
            token, ConfirmationPurpose.SCENES_ORDER, order.pk, user, _binding(order)
        )
        order.status = ScenesStatus.PLACING
        order.send_count += 1
        order.sent_at = timezone.now()
        order.save(update_fields=["status", "send_count", "sent_at", "updated_at"])
    return order


def _finish(order_id: UUID, expected: str, status: str, **fields: Any) -> None:
    """Move from `expected` to `status` once; a concurrent mover wins silently."""
    with transaction.atomic():
        order = ScenesOrder.objects.select_for_update().get(pk=order_id)
        if order.status != expected:
            return
        order.status = status
        for name, value in fields.items():
            setattr(order, name, value)
        if status not in BLOCKING:
            order.cart_key = order.upi_qr_value = order.bridge_url = ""
        order.save()


async def _send(mcp: SwiggyMcp, order: ScenesOrder, lat: float, lng: float) -> None:
    free_echo = None
    if order.checkout_mode == "FREE":
        free_echo = {
            "venueId": order.venue_id,
            "showId": int(order.show_id),
            "ticketId": order.ticket_id,
            "showTime": int(order.show_time),
            "guestCount": order.guest_count,
            "latitude": lat,
            "longitude": lng,
        }
    finish = sync_to_async(_finish)
    try:
        result = await scenes.place_event_order(
            mcp,
            cart_key=order.cart_key,
            payment_method="FREE" if order.checkout_mode == "FREE" else "UPI",
            free_echo=free_echo,
            generate_upi_qr=True if order.checkout_mode == "UPI" else None,
        )
    except Exception as exc:
        if isinstance(exc, SwiggyError) and not flows.is_ambiguous_failure(exc):
            await finish(order.pk, ScenesStatus.PLACING, ScenesStatus.FAILED)
            raise
        logger.warning("scenes.placement_unknown", error_class=type(exc).__name__)
        await finish(order.pk, ScenesStatus.PLACING, ScenesStatus.UNKNOWN)
        return
    word = result.status.upper()
    order_id = result.order_id or ""
    if word in REJECTED_WORDS:
        await finish(order.pk, ScenesStatus.PLACING, ScenesStatus.FAILED)
        raise SwiggyToolError(None)
    if word in CONFIRMED_WORDS:
        await finish(
            order.pk, ScenesStatus.PLACING, ScenesStatus.CONFIRMED, swiggy_order_id=order_id
        )
    elif order.checkout_mode == "UPI" and order_id and result.paas_id:
        cap = float(settings.PAYMENT_WALL_CLOCK_CAP_SECONDS)
        if result.max_poll_ms:
            cap = min(cap, result.max_poll_ms / 1000)
        url = result.upi_intent_url or ""
        await finish(
            order.pk,
            ScenesStatus.PLACING,
            ScenesStatus.PENDING_PAYMENT,
            swiggy_order_id=order_id,
            paas_id=result.paas_id,
            payment_state="pending",
            payment_deadline_at=timezone.now() + timedelta(seconds=cap),
            upi_qr_value=url if result.is_qr_flow and url.startswith("upi://") else "",
            bridge_url=allowed_url(url) or "",
        )
    else:
        await finish(order.pk, ScenesStatus.PLACING, ScenesStatus.UNKNOWN, swiggy_order_id=order_id)


def payment_out(order: ScenesOrder) -> dict[str, Any] | None:
    state = order.payment_state
    if not state:
        return None
    pending = state == "pending"
    return {
        "state": state,
        "bridge_url": (order.bridge_url or None) if pending else None,
        "upi_qr_value": (order.upi_qr_value or None) if pending else None,
        "next_poll_after_ms": settings.PAYMENT_POLL_MIN_MS if pending else None,
        "deadline_at": order.payment_deadline_at,
        "message": PAYMENT_MESSAGES[state],
    }


def _owned(user: User, order_ref: UUID) -> ScenesOrder:
    order = ScenesOrder.objects.filter(pk=order_ref, user=user).first()
    if order is None:
        raise NotFound()
    return order


def _place_result(user: User, order_ref: UUID) -> tuple[int, dict[str, Any]]:
    order = _owned(user, order_ref)
    if order.status == ScenesStatus.CONFIRMED:
        code, message = 201, CONFIRMED_COPY
    elif order.status == ScenesStatus.PENDING_PAYMENT:
        code, message = 202, PAY_COPY
    else:
        code, message = 202, UNKNOWN_COPY
    return code, {
        "order_ref": order.pk,
        "status": order.status,
        "payment": payment_out(order),
        "message": message,
    }


async def place(user: User, order_ref: UUID, token: str) -> tuple[int, dict[str, Any]]:
    """201 confirmed (FREE), 202 awaiting UPI payment or unknown."""
    lat, lng = await sync_to_async(common.campus_location)(user.pk)
    mcp = SwiggyMcp(user.pk)
    await mcp.grant()  # fail before the token is consumed
    await ensure_tools(mcp, scenes.SERVER, [scenes.PLACE.name, scenes.BOOKING_STATUS.name])
    order = await sync_to_async(_begin)(user, order_ref, token)
    await _send(mcp, order, lat, lng)
    result: tuple[int, dict[str, Any]] = await sync_to_async(_place_result)(user, order_ref)
    return result


# ------------------------------------------------------------------------------ status
def _claim_lookup(order: ScenesOrder) -> bool:
    now = timezone.now()
    due = Q(last_payment_check_at__isnull=True) | Q(last_payment_check_at__lte=now - LOOKUP_EVERY)
    return bool(ScenesOrder.objects.filter(due, pk=order.pk).update(last_payment_check_at=now))


async def _reconcile(user: User, order: ScenesOrder) -> None:
    """Look up (never re-send) an unknown outcome, at most once per 10 s."""
    stale = order.sent_at is not None and timezone.now() - order.sent_at > STALE_SENDING
    if order.status == ScenesStatus.PLACING and stale:  # the sending request died
        await sync_to_async(_finish)(order.pk, ScenesStatus.PLACING, ScenesStatus.UNKNOWN)
        order.status = ScenesStatus.UNKNOWN
    if order.status != ScenesStatus.UNKNOWN or not order.swiggy_order_id:
        return
    if not await sync_to_async(_claim_lookup)(order):
        return
    try:
        found = await scenes.get_event_booking_status(
            SwiggyMcp(user.pk), order_id=order.swiggy_order_id
        )
    except SwiggyError as exc:
        logger.warning("scenes.reconcile_failed", error_class=type(exc).__name__)
        return
    closed = CLOSED.get(_BOOKING_STATES.get(found.state, ""))
    if closed:
        await sync_to_async(_finish)(order.pk, ScenesStatus.UNKNOWN, closed[0])


def _detail(user: User, order_ref: UUID) -> dict[str, Any]:
    order = _owned(user, order_ref)
    return {
        "order_ref": order.pk,
        "status": order.status,
        "event_title": order.event_title,
        "show_time_ist": order.show_time_ist,
        "guest_count": order.guest_count,
        "amount_paise": order.amount_paise,
        "payment": payment_out(order),
        "powered_by_swiggy": True,
    }


async def order_get(user: User, order_ref: UUID) -> dict[str, Any]:
    order = await sync_to_async(_owned)(user, order_ref)
    await _reconcile(user, order)
    result: dict[str, Any] = await sync_to_async(_detail)(user, order_ref)
    return result


def _plan(user: User, order_ref: UUID) -> tuple[ScenesOrder, bool]:
    """(order, whether an upstream check is due). Claims the 5 s slot atomically."""
    order = _owned(user, order_ref)
    if order.checkout_mode != "UPI" or not order.payment_state:
        raise PaymentNotPending()
    if order.status != ScenesStatus.PENDING_PAYMENT:
        return order, False
    now = timezone.now()
    wait = (
        UNRESOLVED_RECHECK
        if order.payment_state == "unresolved"
        else timedelta(milliseconds=settings.PAYMENT_POLL_MIN_MS)
    )
    due = Q(last_payment_check_at__isnull=True) | Q(last_payment_check_at__lte=now - wait)
    claimed = ScenesOrder.objects.filter(due, pk=order.pk).update(last_payment_check_at=now)
    return order, bool(claimed)


async def _upstream_payment_state(user: User, order: ScenesOrder) -> str:
    """One status call: check_payment_status if listed for this user, else booking status.
    Scenes has no confirm_order."""
    mcp = SwiggyMcp(user.pk)
    listing = await mcp.list_tools(scenes.SERVER)
    if "check_payment_status" in listing.tools:
        handles = payments.PaymentHandles(
            server="scenes", paas_id=order.paas_id, order_id=order.swiggy_order_id
        )
        status = await payments.check_payment_status(mcp, handles)
        if status.state == "paid" and status.requires_confirmation:
            return "pending"
        return status.state
    found = await scenes.get_event_booking_status(mcp, order_id=order.swiggy_order_id)
    return _BOOKING_STATES.get(found.state, "pending")


async def payment_status(user: User, order_ref: UUID) -> dict[str, Any]:
    order, due = await sync_to_async(_plan)(user, order_ref)
    if due:
        state = await _upstream_payment_state(user, order)
        finish = sync_to_async(_finish)
        if state in CLOSED:
            status, payment_state = CLOSED[state]
            await finish(
                order.pk, ScenesStatus.PENDING_PAYMENT, status, payment_state=payment_state
            )
        elif order.payment_deadline_at and timezone.now() >= order.payment_deadline_at:
            await finish(
                order.pk,
                ScenesStatus.PENDING_PAYMENT,
                ScenesStatus.PENDING_PAYMENT,
                payment_state="unresolved",
                bridge_url="",
                upi_qr_value="",
            )
    current = await sync_to_async(_owned)(user, order_ref)
    return {"order_ref": current.pk, "status": current.status, "payment": payment_out(current)}
