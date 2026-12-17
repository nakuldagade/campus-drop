"""Food-court pre-orders: our own orders, never Swiggy orders (ADR 0021). Integer paise."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from campus.services import pickup_codes
from core.errors import NotFound
from core.models import User
from drop.errors import CartCapExceeded
from fest.errors import PreorderLimit, PreorderNotActive, SlotClosed, SlotFull, VendorClosed
from fest.models import (
    FestEvent,
    FestPickupSlot,
    FestPreorder,
    FestPreorderLine,
    FoodCourtItem,
    FoodCourtVendor,
    PreorderStatus,
)
from fest.services import passes

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from campus.models import PickupPoint

LABEL = "Fest food court. Not a Swiggy order. Pay the vendor at pickup."
PAY_NOTE = "Pay the vendor at pickup."
CAP_PAISE = 100_000


def code_scope(slot_id: object) -> str:
    return f"fest-slot:{slot_id}"


def cutoff_at(slot: FestPickupSlot) -> datetime:
    return slot.starts_at - timedelta(minutes=settings.FEST_PREORDER_SLOT_CUTOFF_MIN)


def point_out(point: PickupPoint) -> dict[str, Any]:
    return {"id": point.pk, "name": point.name, "gate_number": point.gate.number}


def vendors(slug: str | None) -> dict[str, Any]:
    event: FestEvent | None
    if slug:
        event = passes.get_event(slug)
    else:
        event = FestEvent.objects.filter(is_active=True).order_by("starts_on").first()
    if event is None:
        return {"label": LABEL, "vendors": [], "slots": []}
    rows = event.vendors.prefetch_related("items").order_by("name")
    slots = (
        event.slots.filter(ends_at__gt=timezone.now())  # running slots too: marshals need them
        .select_related("pickup_point__gate")
        .order_by("starts_at")
    )
    return {
        "label": LABEL,
        "vendors": [
            {
                "id": v.pk,
                "name": v.name,
                "description": v.description,
                "is_open": v.is_active,
                "items": [
                    {
                        "id": i.pk,
                        "name": i.name,
                        "price_paise": i.price_paise,
                        "is_veg": i.is_veg,
                        "available": v.is_active and i.is_available,
                    }
                    for i in sorted(v.items.all(), key=lambda i: i.name)
                ],
            }
            for v in rows
        ],
        "slots": [
            {
                "id": s.pk,
                "starts_at": s.starts_at,
                "ends_at": s.ends_at,
                "cutoff_at": cutoff_at(s),
                "pickup_point": point_out(s.pickup_point),
                "remaining": max(0, s.capacity - s.booked),
            }
            for s in slots
        ],
    }


def preorder_out(order: FestPreorder) -> dict[str, Any]:
    slot = order.slot
    placed = order.status == PreorderStatus.PLACED
    return {
        "id": order.pk,
        "vendor": {"id": order.vendor.pk, "name": order.vendor.name},
        "slot": {
            "id": slot.pk,
            "starts_at": slot.starts_at,
            "ends_at": slot.ends_at,
            "pickup_point": point_out(slot.pickup_point),
        },
        "lines": [
            {
                "item_id": line.item_id,
                "name": line.name,
                "unit_price_paise": line.unit_price_paise,
                "quantity": line.quantity,
                "line_total_paise": line.unit_price_paise * line.quantity,
            }
            for line in sorted(order.lines.all(), key=lambda x: x.name)
        ],
        "total_paise": order.total_paise,
        "status": order.status,
        "pickup_code": pickup_codes.decrypt(order.pickup_code_ct) if placed else None,
        "pay_note": PAY_NOTE,
        "label": LABEL,
        "collected_at": order.collected_at,
    }


def _query() -> Any:
    return FestPreorder.objects.select_related(
        "vendor", "slot__pickup_point__gate"
    ).prefetch_related("lines")


def mine(user: User) -> dict[str, Any]:
    rows = _query().filter(user=user).order_by("-created_at")
    return {"preorders": [preorder_out(o) for o in rows]}


def _new_code(slot: FestPickupSlot) -> tuple[str, str]:
    """Unique among `placed` pre-orders in the slot (the caller holds the slot lock)."""
    while True:
        code = pickup_codes.generate()
        digest = pickup_codes.code_hash(code_scope(slot.pk), code)
        taken = slot.preorders.filter(status=PreorderStatus.PLACED, pickup_code_hash=digest)
        if not taken.exists():
            return code, digest


def create(
    user: User, vendor_id: UUID, slot_id: UUID, lines: list[tuple[UUID, int]]
) -> dict[str, Any]:
    """Prices come from our DB. The user row lock serialises the limit; the slot lock, capacity."""
    vendor = (
        FoodCourtVendor.objects.select_related("event")
        .filter(pk=vendor_id, event__is_active=True)
        .first()
    )
    if vendor is None:
        raise NotFound()
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        slot = (
            FestPickupSlot.objects.select_for_update()
            .filter(pk=slot_id, event=vendor.event)
            .first()
        )
        if slot is None:
            raise NotFound()
        wanted = [item_id for item_id, _ in lines]
        items = {i.pk: i for i in FoodCourtItem.objects.filter(vendor=vendor, pk__in=wanted)}
        bad = [
            str(item_id)
            for item_id in wanted
            if not vendor.is_active or item_id not in items or not items[item_id].is_available
        ]
        if bad:
            raise VendorClosed(extra={"item_ids": bad})
        if timezone.now() >= cutoff_at(slot):
            raise SlotClosed()
        if slot.booked >= slot.capacity:
            raise SlotFull()
        active = FestPreorder.objects.filter(
            user=user, status=PreorderStatus.PLACED, slot__event=vendor.event
        ).count()
        if active >= settings.FEST_MAX_ACTIVE_PREORDERS:
            raise PreorderLimit()
        total = sum(items[item_id].price_paise * qty for item_id, qty in lines)
        if total > CAP_PAISE:
            raise CartCapExceeded()
        code, digest = _new_code(slot)
        order = FestPreorder.objects.create(
            user=user,
            vendor=vendor,
            slot=slot,
            total_paise=total,
            pickup_code_hash=digest,
            pickup_code_ct=pickup_codes.encrypt(code),
        )
        FestPreorderLine.objects.bulk_create(
            FestPreorderLine(
                preorder=order,
                item=items[item_id],
                name=items[item_id].name,
                unit_price_paise=items[item_id].price_paise,
                quantity=qty,
            )
            for item_id, qty in lines
        )
        slot.booked += 1
        slot.save(update_fields=["booked"])
    return preorder_out(_query().get(pk=order.pk))


def release(order_id: UUID, *, by_user: User | None) -> None:
    """Cancel a placed pre-order and free its slot place. A user may only before the cut-off."""
    with transaction.atomic():
        found = FestPreorder.objects.filter(pk=order_id)
        if by_user is not None:
            found = found.filter(user=by_user)
        order = found.first()
        if order is None:
            raise NotFound()
        slot = FestPickupSlot.objects.select_for_update().get(pk=order.slot_id)
        order = FestPreorder.objects.select_for_update().get(pk=order.pk)
        late = by_user is not None and timezone.now() >= cutoff_at(slot)
        if order.status != PreorderStatus.PLACED or late:
            raise PreorderNotActive()
        order.status = PreorderStatus.CANCELLED
        order.pickup_code_ct = b""
        order.save(update_fields=["status", "pickup_code_ct", "updated_at"])
        slot.booked = max(0, slot.booked - 1)
        slot.save(update_fields=["booked"])


def cancel(user: User, order_id: UUID) -> dict[str, Any]:
    release(order_id, by_user=user)
    return preorder_out(_query().get(pk=order_id))
