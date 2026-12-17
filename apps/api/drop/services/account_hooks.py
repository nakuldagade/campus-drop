"""Hooks core calls through core/services/drop_bridge.py: export, pre-deletion cancel, retention."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.utils import timezone

from campus.models import DropWindow
from core.models import ConfirmationToken
from drop.errors import RoomStateConflict
from drop.models import CartLine, GroupRoom, Order, PaymentState, RoomMember, SplitEntry
from drop.services import rooms, state
from swiggy import vault

if TYPE_CHECKING:
    from datetime import datetime

    from core.models import User

ORDER_DATA_DAYS = 90
WINDOW_DAYS = 180


def export_user(user: User) -> dict[str, Any]:
    memberships = list(
        RoomMember.objects.filter(user=user)
        .select_related("room", "room__drop")
        .order_by("joined_at")
    )
    member_ids = [m.pk for m in memberships]
    room_ids = [m.room_id for m in memberships]
    lines = CartLine.objects.filter(member_id__in=member_ids).select_related("room")
    orders = Order.objects.filter(room_id__in=room_ids).select_related("room")
    shares = SplitEntry.objects.filter(member_id__in=member_ids).select_related("order__room")
    hosted = GroupRoom.objects.filter(host=user, host_vpa_ct__isnull=False)
    return {
        "rooms": [
            {
                "code": m.room.invite_code,
                "restaurant_name": m.room.restaurant_name,
                "status": m.room.status,
                "is_host": m.is_host,
                "drop_date": m.room.drop.date.isoformat(),
            }
            for m in memberships
        ],
        "lines": [
            {
                "room_code": line.room.invite_code,
                "name": line.name,
                "quantity": line.quantity,
                "unit_price_paise": line.unit_price_paise,
            }
            for line in lines
        ],
        "orders": [
            {
                "room_code": o.room.invite_code,
                "status": o.room.status,
                "to_pay_paise": o.to_pay_paise,
                "placed_at": o.placed_at,
                "handed_over_at": o.handed_over_at,
            }
            for o in orders
            if o.is_current
        ],
        "split_entries": [
            {
                "room_code": s.order.room.invite_code,
                "amount_due_paise": s.amount_due_paise,
                "status": s.status,
            }
            for s in shares
        ],
        "host_vpas": [
            {"room_code": r.invite_code, "vpa": vault.decrypt(r.host_vpa_ct)}
            for r in hosted
            if r.host_vpa_ct
        ],
    }


def _cancel_hosted(user: User) -> list[GroupRoom]:
    """Cancel rooms not yet placed. Returns those that had synced the host's cart."""
    synced: list[GroupRoom] = []
    hosted = GroupRoom.objects.filter(host=user, status__in=rooms.CANCELLABLE)
    for room in hosted:
        owns_cart = rooms.holds_own_cart(room)

        def reason(r: GroupRoom) -> None:
            r.cancel_reason = "account_deleted"

        try:
            state.transition(
                room.pk,
                to="CANCELLED",
                expected_from=rooms.CANCELLABLE,
                actor="system",
                mutate=reason,
            )
        except RoomStateConflict:
            continue
        if owns_cart:
            synced.append(room)
    GroupRoom.objects.filter(host=user).update(host_vpa_ct=None)
    return synced


async def cancel_hosted_rooms(user: User) -> None:
    """Run before the Swiggy revoke hook so the best-effort flush still has a token."""
    for room in await sync_to_async(_cancel_hosted)(user):
        await rooms.flush_best_effort(room, "account.cart_flush")


def purge(now: datetime | None = None) -> dict[str, int]:
    """Retention (contract section 5)."""
    now = now or timezone.now()
    day_ago = now - timedelta(days=1)
    counts = {
        "confirmation_tokens": ConfirmationToken.objects.filter(expires_at__lt=day_ago).delete()[0]
    }
    # Echo fields are wiped at terminal states; this catches any left behind.
    counts["payment_echo"] = (
        Order.objects.filter(created_at__lt=day_ago)
        .exclude(paas_id="", cart_id="", echo_lat="", echo_lng="", bridge_url="")
        .exclude(payment_state=PaymentState.PENDING)
        .update(paas_id="", cart_id="", echo_lat="", echo_lng="", bridge_url="")
    )
    counts["pickup_codes"] = Order.objects.filter(
        handed_over_at__lt=day_ago, pickup_code_ct__isnull=False
    ).update(pickup_code_hash="", pickup_code_ct=None)
    old = (now - timedelta(days=ORDER_DATA_DAYS)).date()
    counts["rooms"] = GroupRoom.objects.filter(drop__date__lt=old).delete()[0]
    counts["drop_windows"] = DropWindow.objects.filter(
        date__lt=(now - timedelta(days=WINDOW_DAYS)).date(), rooms__isnull=True
    ).delete()[0]
    return counts
