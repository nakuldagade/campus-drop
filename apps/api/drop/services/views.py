"""Room read models (RoomState, RoomPreview, rooms/mine) and room access checks. No Swiggy calls."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from django.db.models import Count
from django.utils import timezone

from campus.services import drops
from core.errors import NotFound
from drop.errors import NotRoomMember, ProfileIncomplete
from drop.models import CartLine, GroupRoom, Order, RoomMember, RoomStatus
from drop.services import cutoff
from drop.services.money import cap_ratio_bp, cap_state

if TYPE_CHECKING:
    from core.models import User

CART_REPLACE_NOTICE = "Syncing replaces everything in your Swiggy cart."
DELETED_USER = "Deleted user"


def require_profile(user: User) -> None:
    if not (user.display_name and user.section_id):
        raise ProfileIncomplete()


def normalise_code(code: str) -> str:
    return code.strip().upper()


def load_room(user: User, code: str, *, lazy_lock: bool = True) -> GroupRoom:
    """The room for an invite code, 404 unless on the caller's campus. Lazy cut-off lock runs."""
    room = (
        GroupRoom.objects.select_related(*cutoff.LOAD)
        .filter(invite_code=normalise_code(code))
        .first()
    )
    campus_id = user.section.campus_id if user.section else None
    if room is None or campus_id is None or room.drop.campus_id != campus_id:
        raise NotFound()
    return cutoff.lock_if_due(room) if lazy_lock else room


def get_member(room: GroupRoom, user: User) -> RoomMember | None:
    return RoomMember.objects.filter(room=room, user=user).first()


def require_member(room: GroupRoom, user: User) -> RoomMember:
    member = get_member(room, user)
    if member is None:
        raise NotRoomMember()
    return member


def host_name(room: GroupRoom) -> str:
    return (room.host.display_name or "Student") if room.host else DELETED_USER


def current_order(room: GroupRoom) -> Order | None:
    return Order.objects.filter(room=room, is_current=True).first()


def synced_cart_out(room: GroupRoom) -> dict[str, Any] | None:
    snap = room.synced_snapshot
    if not snap or room.synced_at is None:
        return None
    return {
        "synced_at": room.synced_at,
        "items": snap["items"],
        "pricing": snap["pricing"],
        "coupon": snap.get("coupon"),
        "cap": {"cap_paise": 100000, "state": cap_state(snap["pricing"]["to_pay_paise"])},
        "powered_by_swiggy": True,
    }


def items_total(room: GroupRoom) -> int:
    total = 0
    for price, qty in CartLine.objects.filter(room=room).values_list(
        "unit_price_paise", "quantity"
    ):
        total += price * qty
    return total


def room_state(room: GroupRoom, user: User, now: datetime | None = None) -> dict[str, Any]:
    now = now or timezone.now()
    member = require_member(room, user)
    members = list(
        RoomMember.objects.filter(room=room)
        .select_related("user")
        .annotate(line_count=Count("lines"))
        .order_by("-is_host", "joined_at")
    )
    lines = list(CartLine.objects.filter(room=room).order_by("created_at", "menu_item_id"))
    subtotal: dict[Any, int] = {}
    for line in lines:
        subtotal[line.member_id] = subtotal.get(line.member_id, 0) + (
            line.unit_price_paise * line.quantity
        )
    total = sum(subtotal.values())
    order = current_order(room)
    host_member = next((m for m in members if m.is_host), None)
    return {
        "id": room.pk,
        "code": room.invite_code,
        "invite_path": f"/r/{room.invite_code}",
        "version": room.version,
        "status": room.status,
        "drop": drops.summary(room.drop, now),
        "seconds_to_cutoff": max(0, int((room.drop.cutoff_at - now).total_seconds())),
        "restaurant": {"id": room.restaurant_id, "name": room.restaurant_name},
        "host": {
            "member_id": host_member.pk if host_member else None,
            "display_name": host_name(room),
        },
        "me": {"member_id": member.pk, "is_host": member.is_host},
        "members": [
            {
                "member_id": m.pk,
                "display_name": m.user.display_name or "Student",
                "is_host": m.is_host,
                "items_subtotal_paise": subtotal.get(m.pk, 0),
                "line_count": m.line_count,
            }
            for m in members
        ],
        "lines": [
            {
                "member_id": line.member_id,
                "menu_item_id": line.menu_item_id,
                "name": line.name,
                "is_veg": line.is_veg,
                "unit_price_paise": line.unit_price_paise,
                "quantity": line.quantity,
                "line_total_paise": line.unit_price_paise * line.quantity,
            }
            for line in lines
        ],
        "estimate": {
            "items_total_paise": total,
            "cap_paise": 100000,
            "cap_ratio_bp": cap_ratio_bp(total),
            "cap_state": cap_state(total),
            "basis": "menu_prices",
        },
        "synced_cart": synced_cart_out(room),
        "payment_method": room.payment_method or None,
        "current_order_id": order.pk if order else None,
        "split_from_code": room.split_from.invite_code if room.split_from else None,
        "cart_replace_notice": CART_REPLACE_NOTICE,
        "updated_at": room.updated_at,
    }


def room_preview(room: GroupRoom, now: datetime | None = None) -> dict[str, Any]:
    now = now or timezone.now()
    summary = drops.summary(room.drop, now)
    return {
        "code": room.invite_code,
        "status": room.status,
        "restaurant": {"id": room.restaurant_id, "name": room.restaurant_name},
        "host_display_name": host_name(room),
        "member_count": RoomMember.objects.filter(room=room).count(),
        "drop": summary,
        "joinable": room.status == RoomStatus.DRAFT and summary["phase"] == "open",
    }


def rooms_mine(user: User, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or timezone.now()
    yesterday = (now - timedelta(days=1)).date()
    rooms = list(
        GroupRoom.objects.filter(members__user=user, drop__date__gte=yesterday)
        .select_related("drop__pickup_point__gate", "drop__campus")
        .distinct()
    )
    summaries = {s["id"]: s for s in drops.summaries({r.drop for r in rooms}, now)}
    hosted = set(
        RoomMember.objects.filter(user=user, is_host=True, room__in=rooms).values_list(
            "room_id", flat=True
        )
    )
    orders = dict(
        Order.objects.filter(room__in=rooms, is_current=True).values_list("room_id", "id")
    )
    targets: dict[str, datetime] = {r.invite_code: r.drop.delivery_target for r in rooms}
    out = [
        {
            "code": r.invite_code,
            "status": r.status,
            "is_host": r.pk in hosted,
            "restaurant_name": r.restaurant_name,
            "drop": summaries[r.drop_id],
            "current_order_id": orders.get(r.pk),
            "updated_at": r.updated_at,
        }
        for r in rooms
    ]
    out.sort(key=lambda o: targets[str(o["code"])])
    return out
