"""Order view, split ledger and host VPA (#22, #25-#27). Member-only; no upstream calls except the
throttled reconcile lookup on a PLACING order."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from asgiref.sync import sync_to_async
from django.db import transaction
from django.utils import timezone

from campus.services import drops, pickup_codes
from campus.services.today import short_ref
from core.errors import NotFound
from drop.errors import HostOnly, NotRoomMember, RoomStateConflict, SplitNotReady
from drop.models import GroupRoom, Order, RoomMember, RoomStatus, SplitEntry, SplitStatus
from drop.services import placement, split, views
from drop.services.payment_out import payment_out
from swiggy import vault

if TYPE_CHECKING:
    from uuid import UUID

    from core.models import User

CODE_VISIBLE = frozenset({RoomStatus.PLACED, RoomStatus.TRACKING, RoomStatus.AT_POINT})


def load_order(user: User, order_id: UUID) -> tuple[Order, RoomMember]:
    order = (
        Order.objects.select_related(
            "room", "room__host", "room__drop__pickup_point__gate", "room__drop__campus"
        )
        .filter(pk=order_id)
        .first()
    )
    if order is None:
        raise NotFound()
    member = RoomMember.objects.filter(room=order.room, user=user).first()
    if member is None:
        raise NotRoomMember()
    return order, member


def _view(user: User, order_id: UUID) -> dict[str, Any]:
    order, member = load_order(user, order_id)
    room = order.room
    code = None
    if order.is_current and room.status in CODE_VISIBLE and order.pickup_code_ct:
        code = pickup_codes.decrypt(order.pickup_code_ct)
    summary = drops.summary(room.drop)
    snap = order.pricing_snapshot
    return {
        "id": order.pk,
        "room_code": room.invite_code,
        "room_status": room.status,
        "is_host": member.is_host,
        "restaurant_name": room.restaurant_name,
        "payment_method": order.payment_method,
        "placed_at": order.placed_at,
        "pricing_snapshot": {
            "items": snap["items"],
            "pricing": snap["pricing"],
            "coupon": snap.get("coupon"),
        },
        "pickup": {"code": code, "point": summary["pickup_point"], "drop": summary},
        "eta_text": order.eta_text or None,
        "swiggy_status_text": order.swiggy_status_text or None,
        "handed_over_at": order.handed_over_at,
        "swiggy_order_ref": order.swiggy_order_id[-6:]
        if member.is_host and order.swiggy_order_id
        else None,
        # The UPI bridge link is the host's alone.
        "payment": payment_out(order) if member.is_host else None,
        "checking": order.is_current and room.status == RoomStatus.PLACING,
        "powered_by_swiggy": True,
    }


async def order_get(user: User, order_id: UUID) -> dict[str, Any]:
    order, _ = await sync_to_async(load_order)(user, order_id)
    if order.room.status == RoomStatus.PLACING:
        await placement.reconcile(order.pk)
    return await sync_to_async(_view)(user, order_id)


# ------------------------------------------------------------------------------ split
def upi_link(vpa: str, payee: str, amount_paise: int, ref: str) -> str:
    amount = f"{amount_paise // 100}.{amount_paise % 100:02d}"
    return (
        f"upi://pay?pa={quote(vpa, safe='@')}&pn={quote(payee, safe='')}&am={amount}&cu=INR"
        f"&tn={quote(f'Campus Drop {ref}', safe='')}"
    )


def _ready(user: User, order_id: UUID) -> tuple[Order, RoomMember]:
    order, member = load_order(user, order_id)
    if order.placed_at is None:
        raise SplitNotReady()
    return order, member


def get_split(user: User, order_id: UUID) -> dict[str, Any]:
    order, me = _ready(user, order_id)
    room: GroupRoom = order.room
    entries = list(
        SplitEntry.objects.filter(order=order)
        .select_related("member__user")
        .order_by("-member__is_host", "member__joined_at")
    )
    vpa = vault.decrypt(room.host_vpa_ct) if room.host_vpa_ct else None
    payee = views.host_name(room).split()[0]
    items_total = sum(e.items_subtotal_paise for e in entries)
    return {
        "order_id": order.pk,
        "to_pay_paise": order.to_pay_paise,
        "items_total_paise": items_total,
        "extras_signed_paise": order.to_pay_paise - items_total,
        "rule": order.pricing_snapshot.get("split_rule", split.EQUAL),
        "host_vpa_set": vpa is not None,
        "entries": [
            {
                "member_id": e.member_id,
                "display_name": e.member.user.display_name or "Student",
                "is_host": e.member.is_host,
                "items_subtotal_paise": e.items_subtotal_paise,
                "extras_share_signed_paise": e.extras_share_signed_paise,
                "amount_due_paise": e.amount_due_paise,
                "status": e.status,
                "marked_paid_at": e.marked_paid_at,
                "confirmed_at": e.confirmed_at,
                "upi_link": upi_link(vpa, payee, e.amount_due_paise, short_ref(room.pk))
                if vpa
                and e.member_id == me.pk
                and not e.member.is_host
                and room.status != RoomStatus.CANCELLED
                else None,
            }
            for e in entries
        ],
    }


def mark_paid(user: User, order_id: UUID, member_id: UUID) -> dict[str, Any]:
    order, me = _ready(user, order_id)
    if order.room.status == RoomStatus.CANCELLED:
        raise RoomStateConflict(
            "This order was cancelled. Nothing is owed.",
            extra={"current_status": order.room.status, "version": order.room.version},
        )
    if member_id != me.pk and not me.is_host:
        raise HostOnly("Only the host can update someone else's share.")
    with transaction.atomic():
        entry = (
            SplitEntry.objects.select_for_update().filter(order=order, member_id=member_id).first()
        )
        if entry is None:
            raise NotFound()
        now = timezone.now()
        if me.is_host and entry.status in {SplitStatus.DUE, SplitStatus.MARKED_PAID}:
            entry.status, entry.confirmed_at = SplitStatus.CONFIRMED, now
        elif not me.is_host and entry.status == SplitStatus.DUE:
            entry.status, entry.marked_paid_at = SplitStatus.MARKED_PAID, now
        else:
            raise RoomStateConflict(
                "That share cannot be changed now.",
                extra={"current_status": order.room.status, "version": order.room.version},
            )
        entry.save()
    return get_split(user, order_id)


def set_host_vpa(user: User, order_id: UUID, vpa: str | None) -> None:
    order, me = load_order(user, order_id)
    if not me.is_host:
        raise HostOnly()
    value = vault.encrypt(vpa) if vpa else None
    GroupRoom.objects.filter(pk=order.room_id).update(host_vpa_ct=value)
