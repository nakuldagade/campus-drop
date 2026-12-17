"""Sync the room to the host's Swiggy cart: flush, update, get, verify, snapshot (ADR 0015).

Also coupons (#16, #17) and payment options (#18). Swiggy calls never run inside a transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.db import IntegrityError
from django.utils import timezone

from drop.errors import (
    CartReplaceAckRequired,
    HostCartBusy,
    HostOnly,
    RestaurantNotOpen,
    RoomEmpty,
    RoomStateConflict,
    SwiggyCartMismatch,
)
from drop.models import CartLine, GroupRoom, RoomStatus
from drop.services import rooms, snapshot, state, views
from swiggy.errors import SwiggyToolError
from swiggy.tools import food

if TYPE_CHECKING:
    from core.models import User

QUOTE_STATES = frozenset({RoomStatus.SYNCED, RoomStatus.AWAITING_CONFIRM})


def host_room(user: User, code: str, allowed: frozenset[str]) -> GroupRoom:
    """The caller's hosted room in one of `allowed` states, else 403/409."""
    room = views.load_room(user, code)
    if not views.require_member(room, user).is_host:
        raise HostOnly()
    if room.status not in allowed:
        raise RoomStateConflict(extra={"current_status": room.status, "version": room.version})
    return room


def check_cart_free(room: GroupRoom) -> None:
    other = (
        GroupRoom.objects.filter(host_id=room.host_id, status__in=state.CART_HOLDING)
        .exclude(pk=room.pk)
        .first()
    )
    if other is not None:
        raise HostCartBusy(extra={"room_code": other.invite_code})


def merged_lines(room: GroupRoom) -> list[food.CartLineIn]:
    """One cart entry per menu item, quantities summed across members, with default variants."""
    quantity: dict[str, int] = {}
    variants: dict[str, tuple[tuple[str, str], ...]] = {}
    for line in CartLine.objects.filter(room=room).order_by("menu_item_id", "created_at"):
        quantity[line.menu_item_id] = quantity.get(line.menu_item_id, 0) + line.quantity
        variants.setdefault(
            line.menu_item_id,
            tuple((v["group_id"], v["variation_id"]) for v in line.variants),
        )
    return [food.CartLineIn(i, q, variants=variants[i]) for i, q in quantity.items()]


def verify_cart(cart: food.Cart, lines: list[food.CartLineIn]) -> None:
    got = cart.quantities()
    missing = [ln.menu_item_id for ln in lines if ln.menu_item_id not in got]
    changed = [
        ln.menu_item_id
        for ln in lines
        if ln.menu_item_id in got and got[ln.menu_item_id] != ln.quantity
    ]
    wanted = {ln.menu_item_id for ln in lines}
    changed += [i for i in got if i not in wanted]
    if missing or changed:
        raise SwiggyCartMismatch(
            extra={"missing_menu_item_ids": missing, "changed_menu_item_ids": changed}
        )


def store_snapshot(room: GroupRoom, snap: dict[str, Any], cart: food.Cart) -> None:
    """Mutation callback body shared by sync, coupon and price-changed."""
    room.synced_snapshot = snap
    room.synced_at = timezone.now()
    room.synced_items_hash = snapshot.items_hash(cart)
    room.synced_to_pay_paise = snap["pricing"]["to_pay_paise"]
    room.coupon_code = snapshot.applied_code(snap)


def to_synced(room_id: Any, version: int, snap: dict[str, Any], cart: food.Cart) -> None:
    """→ SYNCED with the fresh snapshot, only if nothing changed since `version`."""

    def mutate(locked: GroupRoom) -> None:
        if locked.version - 1 != version:
            raise RoomStateConflict(
                "The room changed while syncing. Sync again.",
                extra={"current_status": locked.status, "version": locked.version - 1},
            )
        store_snapshot(locked, snap, cart)

    try:
        state.transition(
            room_id,
            to=RoomStatus.SYNCED,
            expected_from=state.SYNC_FROM,
            actor="host",
            mutate=mutate,
        )
    except IntegrityError as exc:
        if "drop_room_one_cart_holder" in str(exc):
            raise HostCartBusy() from None
        raise


def _sync_plan(user: User, code: str) -> tuple[GroupRoom, list[food.CartLineIn]]:
    room = host_room(user, code, state.SYNC_FROM)
    lines = merged_lines(room)
    if not lines:
        raise RoomEmpty()
    check_cart_free(room)
    return room, lines


async def push_cart(room: GroupRoom, lines: list[food.CartLineIn]) -> None:
    """flush → update → get → verify → snapshot → SYNCED."""
    gateway = rooms.host_gateway(room)
    try:
        cart = await gateway.sync_cart(
            room.restaurant_id, room.address_id, room.restaurant_name, lines
        )
    except SwiggyToolError as exc:
        if exc.reason == "restaurant_closed":
            raise RestaurantNotOpen() from None
        raise
    verify_cart(cart, lines)
    snap = snapshot.build(cart, timezone.now())
    if snap is None:
        raise SwiggyCartMismatch(
            extra={
                "missing_menu_item_ids": [ln.menu_item_id for ln in lines],
                "changed_menu_item_ids": [],
            }
        )
    await sync_to_async(to_synced)(room.pk, room.version, snap, cart)


async def sync_room(user: User, code: str, *, ack: bool) -> dict[str, Any]:
    if not ack:
        raise CartReplaceAckRequired()
    room, lines = await sync_to_async(_sync_plan)(user, code)
    await push_cart(room, lines)
    return await rooms.state_for(user, code)


# ------------------------------------------------------------------------------ coupons
async def list_coupons(user: User, code: str, method: str) -> dict[str, Any]:
    room = await sync_to_async(host_room)(user, code, QUOTE_STATES)
    result = await rooms.host_gateway(room).coupons(room.restaurant_id, room.address_id)
    cod = method == "COD"
    shown, hidden = result.for_method("COD" if cod else "UPI")
    best = result.best("COD" if cod else "UPI")

    def out(c: food.Coupon) -> dict[str, Any]:
        valid: list[str] | None = None
        if c.cod_applicable is True:
            valid = ["COD", "UPI"]
        elif c.cod_applicable is False:
            valid = ["UPI"]
        return {
            "code": c.coupon_code,
            "title": c.title or c.coupon_code,
            "description": (c.model_extra or {}).get("description"),
            "discount_paise": c.discount_paise,
            "applicable": c.applicable is True,
            "valid_for": valid,
        }

    ordered = sorted(shown, key=lambda c: c.applicable is not True)
    return {
        "payment_method": method,
        "best": out(best) if best else None,
        "coupons": [out(c) for c in ordered],
        "hidden_for_cod": hidden,
        "powered_by_swiggy": True,
    }


async def set_coupon(user: User, code: str, coupon: str | None, method: str) -> dict[str, Any]:
    room = await sync_to_async(host_room)(user, code, QUOTE_STATES)
    if coupon is None:
        # No tool removes a coupon: a full re-sync does (ADR 0015).
        lines = await sync_to_async(merged_lines)(room)
        await sync_to_async(check_cart_free)(room)
        await push_cart(room, lines)
        return await rooms.state_for(user, code)
    gateway = rooms.host_gateway(room)
    offered = await gateway.coupons(room.restaurant_id, room.address_id)
    titles = {c.coupon_code: c.title or c.coupon_code for c in offered.all()}
    if method == "COD":
        valid = {c.coupon_code for c in offered.all() if c.cod_applicable is True}
        if coupon not in valid:
            raise SwiggyToolError("This coupon requires online payment")
    cart_id = (room.synced_snapshot or {}).get("cart_id")
    await gateway.apply_coupon(coupon, room.address_id, cart_id)
    cart = await gateway.get_cart(room.address_id, room.restaurant_name)
    lines = await sync_to_async(merged_lines)(room)
    verify_cart(cart, lines)
    snap = snapshot.build(cart, timezone.now(), titles=titles)
    if snap is None:
        raise SwiggyCartMismatch(extra={"missing_menu_item_ids": [], "changed_menu_item_ids": []})
    await sync_to_async(to_synced)(room.pk, room.version, snap, cart)
    return await rooms.state_for(user, code)


# ------------------------------------------------------------------------------ payment options
def options_out(options: food.PaymentOptions) -> dict[str, Any]:
    upi = options.upi_qr_available
    cod = options.cod_available
    return {
        "cod": cod,
        "upi": upi,
        "upi_flow": "bridge_qr" if upi else None,
        "default": "COD" if cod or not upi else "UPI",
        "any_available": cod or upi,
    }


async def payment_options(user: User, code: str) -> dict[str, Any]:
    room = await sync_to_async(host_room)(user, code, state.SYNC_FROM | {RoomStatus.DRAFT})
    result = await rooms.host_gateway(room).payment_options(room.address_id)
    return options_out(result)
