"""POST rooms/{code}/confirmation (ADR 0011): fresh cart, compare with what the user saw, check
the cap and the payment method, issue the token, move to AWAITING_CONFIRM."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.utils import timezone

from campus.services import drops
from core.models import ConfirmationPurpose
from core.services import confirmation
from drop.errors import CartCapExceeded, PaymentMethodUnavailable, PriceChanged, VersionConflict
from drop.models import CartLine, GroupRoom, RoomMember, RoomStatus
from drop.services import rooms, snapshot, split, state, sync, views
from drop.services.money import CAP_PAISE

if TYPE_CHECKING:
    from core.models import User
    from swiggy.tools import food

LATE_AFTER = timedelta(minutes=30)


def binding_for(room: GroupRoom, *, version: int | None = None) -> dict[str, Any]:
    """The food_place binding from current DB state. `version` overrides room.version for
    callers inside a transition, where it is already incremented."""
    return confirmation.food_binding(
        room_version=room.version if version is None else version,
        items_hash=room.synced_items_hash,
        to_pay_paise=room.synced_to_pay_paise or 0,
        payment_method=room.payment_method,
        coupon_code=room.coupon_code,
        restaurant_id=room.restaurant_id,
        address_id=room.address_id,
    )


def member_quantities(room: GroupRoom) -> tuple[dict[str, dict[str, int]], str]:
    """(member_id -> {menu_item_id: qty}, host member id)."""
    quantities: dict[str, dict[str, int]] = {}
    for line in CartLine.objects.filter(room=room):
        quantities.setdefault(str(line.member_id), {})[line.menu_item_id] = line.quantity
    host = RoomMember.objects.get(room=room, is_host=True)
    return quantities, str(host.pk)


def shares_for(room: GroupRoom, snap: dict[str, Any]) -> tuple[list[split.Share], str]:
    quantities, host_id = member_quantities(room)
    figures = [split.CartItemFigure(i["menu_item_id"], i["subtotal_paise"]) for i in snap["items"]]
    return split.compute_split(figures, quantities, snap["pricing"]["to_pay_paise"], host_id)


def _plan(user: User, code: str, expected_version: int) -> GroupRoom:
    room = sync.host_room(user, code, sync.QUOTE_STATES)
    if room.version != expected_version:
        raise VersionConflict(extra={"version": room.version})
    return room


def _price_changed(room: GroupRoom, snap: dict[str, Any] | None, cart: food.Cart) -> None:
    """Store the fresh figures (version bumps, token superseded) and raise 409 price-changed."""
    changed = snap is not None and (
        snapshot.items_hash(cart) != room.synced_items_hash
        or snap["pricing"]["to_pay_paise"] != room.synced_to_pay_paise
    )
    if changed and snap is not None:
        sync.to_synced(room.pk, room.version, snap, cart)
    fresh = GroupRoom.objects.get(pk=room.pk)
    out = views.synced_cart_out(fresh)
    if out is not None:
        out["synced_at"] = out["synced_at"].isoformat()
    raise PriceChanged(extra={"synced_cart": out, "version": fresh.version})


def _issue(user: User, room: GroupRoom, method: str, snap: dict[str, Any]) -> dict[str, Any]:
    issued: dict[str, Any] = {}

    def mutate(locked: GroupRoom) -> None:
        if locked.version - 1 != room.version:
            raise VersionConflict(extra={"version": locked.version - 1})
        locked.payment_method = method
        token, expires_at = confirmation.issue(
            ConfirmationPurpose.FOOD_PLACE, locked.pk, user, binding_for(locked)
        )
        issued.update(token=token, expires_at=expires_at, version=locked.version)

    if room.status == RoomStatus.SYNCED:
        state.transition(
            room.pk,
            to=RoomStatus.AWAITING_CONFIRM,
            expected_from={RoomStatus.SYNCED},
            actor="host",
            mutate=mutate,
        )
    else:
        state.mutate_room(room.pk, expected_from={RoomStatus.AWAITING_CONFIRM}, mutate=mutate)

    shares, _ = shares_for(room, snap)
    names = {
        str(m.pk): m.user.display_name or "Student"
        for m in RoomMember.objects.filter(room=room).select_related("user")
    }
    now = timezone.now()
    return {
        "confirmation_token": issued["token"],
        "expires_at": issued["expires_at"],
        "room_version": issued["version"],
        "summary": {
            "restaurant_name": room.restaurant_name,
            "payment_method": method,
            "drop": drops.summary(room.drop, now),
            "items": snap["items"],
            "pricing": snap["pricing"],
            "coupon": snap["coupon"],
            "shares_preview": [
                {
                    "member_id": s.member_id,
                    "display_name": names.get(s.member_id, "Student"),
                    "amount_due_paise": s.amount_due_paise,
                }
                for s in shares
            ],
            "late_warning": now + LATE_AFTER > room.drop.delivery_target,
        },
    }


async def request_confirmation(
    user: User, code: str, *, method: str, expected_to_pay: int, expected_version: int
) -> dict[str, Any]:
    room = await sync_to_async(_plan)(user, code, expected_version)
    gateway = rooms.host_gateway(room)
    cart = await gateway.get_cart(room.address_id, room.restaurant_name)
    old_titles = {}
    previous = (room.synced_snapshot or {}).get("coupon")
    if previous and previous.get("title"):
        old_titles[previous["code"]] = previous["title"]
    snap = snapshot.build(cart, timezone.now(), titles=old_titles)
    if (
        snap is None
        or snapshot.items_hash(cart) != room.synced_items_hash
        or snap["pricing"]["to_pay_paise"] != room.synced_to_pay_paise
        or expected_to_pay != room.synced_to_pay_paise
    ):
        await sync_to_async(_price_changed)(room, snap, cart)
    assert snap is not None  # noqa: S101 - _price_changed always raises
    total = snap["pricing"]["to_pay_paise"]
    if total > CAP_PAISE:
        raise CartCapExceeded(
            extra={"cap_paise": CAP_PAISE, "total_paise": total, "split_suggested": True}
        )
    options = sync.options_out(await gateway.payment_options(room.address_id))
    if not options["cod" if method == "COD" else "upi"]:
        raise PaymentMethodUnavailable()
    return await sync_to_async(_issue)(user, room, method, snap)
