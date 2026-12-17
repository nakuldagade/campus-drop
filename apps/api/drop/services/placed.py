"""Side effects of -> PLACED, inside the transition's transaction (ADR 0010, 0017, 0018)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.utils import timezone

from campus.services import pickup_codes
from drop.models import CartLine, Order, RoomMember, SplitEntry, SplitStatus
from drop.services import split

if TYPE_CHECKING:
    from uuid import UUID

    from drop.models import GroupRoom

CODE_TRIES = 20


def code_scope(drop_id: UUID) -> str:
    return f"drop:{drop_id}"


def wipe_payment_echo(order: Order) -> None:
    order.echo_lat = ""
    order.echo_lng = ""
    order.bridge_url = ""
    order.paas_id = ""
    order.cart_id = ""


def _save_with_code(order: Order) -> None:
    scope = code_scope(order.drop_id)
    for _ in range(CODE_TRIES):
        code = pickup_codes.generate()
        order.pickup_code_hash = pickup_codes.code_hash(scope, code)
        order.pickup_code_ct = pickup_codes.encrypt(code)
        try:
            with transaction.atomic():
                order.save()
            return
        except IntegrityError as exc:
            if "drop_order_live_code_uniq" not in str(exc):
                raise
    raise RuntimeError("could not allocate a pickup code")


def _create_split(room: GroupRoom, order: Order) -> None:
    members = list(RoomMember.objects.filter(room=room).order_by("-is_host", "joined_at"))
    if not members:
        return
    host_id = str(members[0].pk)  # the host sorts first; a deleted host leaves a member
    quantities: dict[str, dict[str, int]] = {}
    for line in CartLine.objects.filter(room=room):
        quantities.setdefault(str(line.member_id), {})[line.menu_item_id] = line.quantity
    figures = [
        split.CartItemFigure(i["menu_item_id"], i["subtotal_paise"])
        for i in order.pricing_snapshot["items"]
    ]
    shares, rule = split.compute_split(figures, quantities, order.to_pay_paise, host_id)
    order.pricing_snapshot = {**order.pricing_snapshot, "split_rule": rule}
    now = timezone.now()
    SplitEntry.objects.bulk_create(
        SplitEntry(
            order=order,
            member_id=s.member_id,
            items_subtotal_paise=s.items_subtotal_paise,
            extras_share_signed_paise=s.extras_share_signed_paise,
            amount_due_paise=s.amount_due_paise,
            status=SplitStatus.CONFIRMED if s.member_id == host_id else SplitStatus.DUE,
            confirmed_at=now if s.member_id == host_id else None,
        )
        for s in shares
    )


def mark_placed(room: GroupRoom, order: Order) -> None:
    """Set placed_at, the pickup code and the split ledger, and save the order."""
    order.placed_at = timezone.now()
    wipe_payment_echo(order)
    _create_split(room, order)
    _save_with_code(order)
