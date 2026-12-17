"""Group rooms: create (incl. split), join, lines, lock, cancel and the read endpoints.

Async orchestrators call Swiggy (through drop.gateway) outside any database transaction and use
short sync helpers for the transactions (ADR 0010).
"""

from __future__ import annotations

import contextlib
import secrets
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction
from django.utils import timezone

from campus.models import DropWindow
from campus.services import drops
from core.errors import NotFound
from core.models import AuditStatus, User
from core.services import audit
from drop.errors import (
    CANCEL_AFTER_PLACING_COPY,
    AddressNotFound,
    AlreadyHostingInDrop,
    CartCapExceeded,
    CartReplaceAckRequired,
    DropNotOpen,
    HostOnly,
    NotRoomMember,
    RestaurantNotOpen,
    RestaurantOutOfRadius,
    RoomEmpty,
    RoomStateConflict,
    VersionConflict,
)
from drop.gateway import FoodGateway, get_gateway
from drop.models import CartLine, GroupRoom, RoomMember, RoomStatus
from drop.services import menu_cache, state, views
from drop.services.money import CAP_PAISE
from swiggy.errors import SwiggyNotConnected, SwiggyReauthRequired

if TYPE_CHECKING:
    import uuid

    from drop.schemas import LineIn

logger = structlog.get_logger(__name__)

INVITE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32 without I, L, O, U
HOST_RECONNECT = "The host needs to reconnect Swiggy."
ADDRESS_PAGES = 3


def new_invite_code() -> str:
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(6))


def host_gateway(room: GroupRoom) -> FoodGateway:
    if room.host_id is None:
        raise SwiggyReauthRequired(HOST_RECONNECT)
    return get_gateway(room.host_id)


# ------------------------------------------------------------------------------ create
def _precheck_create(
    user: User, drop_id: uuid.UUID, split_from_code: str | None
) -> tuple[DropWindow, GroupRoom | None]:
    views.require_profile(user)
    window = (
        DropWindow.objects.select_related("pickup_point__gate", "campus", "merged_into")
        .filter(pk=drop_id)
        .first()
    )
    if window is None:
        raise NotFound()
    window = drops.resolve(window)
    phase = drops.phase(window)
    if window.campus_id != user.section.campus_id or phase != "open":  # type: ignore[union-attr]
        raise DropNotOpen(extra={"phase": phase})
    mine = (
        GroupRoom.objects.filter(host=user, drop=window)
        .exclude(status=RoomStatus.CANCELLED)
        .first()
    )
    if mine is not None:
        raise AlreadyHostingInDrop(extra={"room_code": mine.invite_code})
    source: GroupRoom | None = None
    if split_from_code:
        source = GroupRoom.objects.filter(invite_code=views.normalise_code(split_from_code)).first()
        if source is None or source.drop.campus_id != window.campus_id:
            raise NotFound()
        member = views.get_member(source, user)
        if member is None or member.is_host:
            raise NotRoomMember()
        if source.status != RoomStatus.DRAFT:
            raise RoomStateConflict(
                extra={"current_status": source.status, "version": source.version}
            )
    return window, source


async def _verify_address(gateway: FoodGateway, address_id: str) -> None:
    for page in range(1, ADDRESS_PAGES + 1):
        result = await gateway.addresses(page)
        if any(a.id == address_id for a in result.addresses):
            return
        if not result.pagination.has_more:
            break
    raise AddressNotFound()


def _persist_create(
    user: User,
    window: DropWindow,
    source: GroupRoom | None,
    *,
    restaurant_id: str,
    restaurant_name: str,
    address_id: str,
    move_lines: bool,
) -> GroupRoom:
    now = timezone.now()
    for _ in range(5):
        try:
            with transaction.atomic():
                if source is not None:
                    if source.restaurant_id != restaurant_id or source.drop_id != window.pk:
                        raise RoomStateConflict(
                            "A split room must use the same restaurant and drop."
                        )
                    locked = GroupRoom.objects.select_for_update().get(pk=source.pk)
                    if locked.status != RoomStatus.DRAFT:
                        raise RoomStateConflict(
                            extra={"current_status": locked.status, "version": locked.version}
                        )
                room = GroupRoom.objects.create(
                    drop=window,
                    host=user,
                    restaurant_id=restaurant_id,
                    restaurant_name=restaurant_name[:200],
                    address_id=address_id,
                    invite_code=new_invite_code(),
                    cart_replace_ack_at=now,
                    split_from=source,
                )
                host_member = RoomMember.objects.create(room=room, user=user, is_host=True)
                if source is not None:
                    old = RoomMember.objects.filter(room=source, user=user, is_host=False).first()
                    if old is None:
                        raise NotRoomMember()
                    if move_lines:
                        moved = [
                            CartLine(
                                room=room,
                                member=host_member,
                                menu_item_id=line.menu_item_id,
                                name=line.name,
                                unit_price_paise=line.unit_price_paise,
                                quantity=line.quantity,
                                is_veg=line.is_veg,
                                variants=line.variants,
                            )
                            for line in CartLine.objects.filter(member=old)
                        ]
                        CartLine.objects.bulk_create(moved)
                    # The caller leaves the source room (their lines moved or are dropped).
                    old.delete()
                    GroupRoom.objects.filter(pk=source.pk).update(
                        version=locked.version + 1, updated_at=now
                    )
                return room
        except IntegrityError as exc:
            text = str(exc)
            if "drop_room_one_per_host_drop" in text:
                raise AlreadyHostingInDrop() from None
            if "invite_code" not in text:
                raise
    raise RuntimeError("could not allocate an invite code")


async def create_room(
    user: User,
    *,
    drop_id: uuid.UUID,
    restaurant_id: str,
    address_id: str,
    ack: bool,
    split_from_code: str | None,
    move_my_lines: bool | None,
) -> dict[str, Any]:
    if not ack:
        raise CartReplaceAckRequired()
    window, source = await sync_to_async(_precheck_create)(user, drop_id, split_from_code)
    gateway = get_gateway(user.pk)
    await _verify_address(gateway, address_id)
    page = await menu_cache.get_menu_page(
        gateway, user.pk, restaurant_id, address_id, 1, refresh=True
    )
    restaurant = page["restaurant"]
    if not restaurant["is_open"]:
        raise RestaurantNotOpen()
    distance = restaurant.get("distance_km")
    radius = window.campus.restaurant_radius_m
    if distance is not None and distance * 1000 > radius:
        raise RestaurantOutOfRadius()
    move = True if move_my_lines is None and source is not None else bool(move_my_lines)
    room = await sync_to_async(_persist_create)(
        user,
        window,
        source,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant["name"] or "Restaurant",
        address_id=address_id,
        move_lines=move,
    )
    return await state_for(user, room.invite_code)


# ------------------------------------------------------------------------------ reads
def _state_for(user: User, code: str) -> dict[str, Any]:
    return views.room_state(views.load_room(user, code), user)


state_for = sync_to_async(_state_for)


def room_get(user: User, code: str) -> dict[str, Any]:
    room = views.load_room(user, code)
    member = views.get_member(room, user)
    return {
        "preview": views.room_preview(room),
        "state": views.room_state(room, user) if member else None,
    }


def state_since(user: User, code: str, since: int | None) -> tuple[int, dict[str, Any] | None]:
    """(version, state or None when unchanged). One indexed read plus the membership check."""
    room = views.load_room(user, code)
    views.require_member(room, user)
    if since is not None and since == room.version:
        return room.version, None
    return room.version, views.room_state(room, user)


# ------------------------------------------------------------------------------ join
def join_room(user: User, code: str) -> dict[str, Any]:
    room = views.load_room(user, code)
    if views.get_member(room, user) is not None:
        return views.room_state(room, user)
    views.require_profile(user)
    phase = drops.phase(room.drop)
    if phase != "open":
        raise DropNotOpen(extra={"phase": phase})
    if room.status != RoomStatus.DRAFT:
        raise RoomStateConflict(extra={"current_status": room.status, "version": room.version})

    def add(r: GroupRoom) -> None:
        RoomMember.objects.get_or_create(room=r, user=user)

    with contextlib.suppress(IntegrityError):
        state.mutate_room(room.pk, expected_from={RoomStatus.DRAFT}, mutate=add)
    return views.room_state(views.load_room(user, code, lazy_lock=False), user)


# ------------------------------------------------------------------------------ lines
def _plan_lines(
    user: User, code: str, member_id: uuid.UUID | None, lines: list[LineIn]
) -> dict[str, Any]:
    room = views.load_room(user, code)
    me = views.require_member(room, user)
    target = me
    if member_id is not None and member_id != me.pk:
        if not me.is_host:
            raise HostOnly()
        found = RoomMember.objects.filter(room=room, pk=member_id).first()
        if found is None:
            raise NotRoomMember()
        target = found
    if room.status == RoomStatus.DRAFT:
        if target.pk != me.pk:
            raise RoomStateConflict(
                "Only the member can change their items before the room locks.",
                extra={"current_status": room.status, "version": room.version},
            )
    elif room.status in state.EDITABLE_AFTER_LOCK:
        if not me.is_host:
            raise HostOnly("The room is locked. Only the host can reduce items.")
    else:
        raise RoomStateConflict(extra={"current_status": room.status, "version": room.version})
    existing = {line.menu_item_id for line in CartLine.objects.filter(member=target, room=room)}
    return {
        "room": room,
        "target": target,
        "new_ids": [line.menu_item_id for line in lines if line.menu_item_id not in existing],
    }


def _apply_lines(
    room: GroupRoom,
    target: RoomMember,
    lines: list[LineIn],
    resolved: dict[str, menu_cache.Item],
    if_match: int,
) -> GroupRoom:
    was_draft = room.status == RoomStatus.DRAFT

    def mutate(locked: GroupRoom) -> None:
        if locked.version - 1 != if_match:
            raise VersionConflict(extra={"version": locked.version - 1})
        current = {ln.menu_item_id: ln for ln in CartLine.objects.filter(member=target)}
        others = sum(
            ln.unit_price_paise * ln.quantity
            for ln in CartLine.objects.filter(room=locked).exclude(member=target)
        )
        rows: list[CartLine] = []
        total = others
        for line in lines:
            old = current.get(line.menu_item_id)
            if not was_draft and (old is None or line.quantity > old.quantity):
                raise RoomStateConflict(
                    "After the room locks, items can only be reduced.",
                    extra={"current_status": locked.status, "version": locked.version},
                )
            if old is not None:
                price, name, veg, variants = (
                    old.unit_price_paise,
                    old.name,
                    old.is_veg,
                    old.variants,
                )
            else:
                item = resolved[line.menu_item_id]
                price, name, veg, variants = (
                    item["price_paise"], item["name"], item["is_veg"], item["variants"],
                )  # fmt: skip
            total += price * line.quantity
            rows.append(
                CartLine(
                    room=locked,
                    member=target,
                    menu_item_id=line.menu_item_id,
                    name=name[:200],
                    unit_price_paise=price,
                    quantity=line.quantity,
                    is_veg=veg,
                    variants=variants,
                )
            )
        if total > CAP_PAISE:
            raise CartCapExceeded(
                extra={"cap_paise": CAP_PAISE, "total_paise": total, "split_suggested": True}
            )
        CartLine.objects.filter(member=target).delete()
        CartLine.objects.bulk_create(rows)
        if not was_draft:
            locked.synced_snapshot = None
            locked.synced_items_hash = ""
            locked.synced_at = None
            locked.synced_to_pay_paise = None
            locked.payment_method = ""
            locked.coupon_code = ""

    if was_draft or room.status == RoomStatus.LOCKED:
        return state.mutate_room(room.pk, expected_from={room.status}, mutate=mutate)
    return state.transition(
        room.pk,
        to=RoomStatus.LOCKED,
        expected_from={room.status},
        actor="host",
        mutate=mutate,
    )


async def put_lines(
    user: User,
    code: str,
    *,
    if_match: int,
    member_id: uuid.UUID | None,
    lines: list[LineIn],
) -> dict[str, Any]:
    plan = await sync_to_async(_plan_lines)(user, code, member_id, lines)
    room: GroupRoom = plan["room"]
    resolved: dict[str, menu_cache.Item] = {}
    if plan["new_ids"]:
        try:
            resolved = await menu_cache.resolve_items(
                host_gateway(room),
                room.host_id,
                room.restaurant_id,
                room.address_id,
                plan["new_ids"],
            )
        except (SwiggyNotConnected, SwiggyReauthRequired):
            raise SwiggyReauthRequired(HOST_RECONNECT) from None
    await sync_to_async(_apply_lines)(room, plan["target"], lines, resolved, if_match)
    return await state_for(user, code)


# ------------------------------------------------------------------------------ lock, cancel
def _host_room(user: User, code: str) -> tuple[GroupRoom, RoomMember]:
    room = views.load_room(user, code)
    member = views.require_member(room, user)
    if not member.is_host:
        raise HostOnly()
    return room, member


def lock_room(user: User, code: str) -> dict[str, Any]:
    room, _ = _host_room(user, code)
    if room.status != RoomStatus.DRAFT:
        raise RoomStateConflict(extra={"current_status": room.status, "version": room.version})
    if not CartLine.objects.filter(room=room).exists():
        raise RoomEmpty()
    state.transition(room.pk, to=RoomStatus.LOCKED, expected_from={RoomStatus.DRAFT}, actor="host")
    return views.room_state(views.load_room(user, code, lazy_lock=False), user)


CANCELLABLE = frozenset(
    {
        RoomStatus.DRAFT,
        RoomStatus.LOCKED,
        RoomStatus.SYNCED,
        RoomStatus.AWAITING_CONFIRM,
        RoomStatus.CART_CHANGED,
        RoomStatus.FAILED,
    }
)


def holds_own_cart(room: GroupRoom) -> bool:
    """True if the host's Swiggy cart can only be this room's, so flushing it is safe."""
    if room.synced_at is None or room.status in {RoomStatus.CART_CHANGED, RoomStatus.FAILED}:
        return False
    return not (
        GroupRoom.objects.filter(host_id=room.host_id, status__in=state.CART_HOLDING)
        .exclude(pk=room.pk)
        .exists()
    )


def _cancel(user: User, code: str) -> tuple[GroupRoom, bool]:
    room, _ = _host_room(user, code)
    if room.status not in CANCELLABLE:
        raise RoomStateConflict(
            CANCEL_AFTER_PLACING_COPY,
            extra={"current_status": room.status, "version": room.version},
        )

    owns_cart = holds_own_cart(room)

    def reason(r: GroupRoom) -> None:
        r.cancel_reason = "host"

    state.transition(
        room.pk, to=RoomStatus.CANCELLED, expected_from=CANCELLABLE, actor="host", mutate=reason
    )
    return room, owns_cart


async def cancel_room(user: User, code: str) -> dict[str, Any]:
    room, was_synced = await sync_to_async(_cancel)(user, code)
    if was_synced:
        await flush_best_effort(room, "room.cancel_flush")
    return await state_for(user, code)


async def flush_best_effort(room: GroupRoom, event: str) -> None:
    """Empty the host's Swiggy cart; a failure is audited and ignored."""
    status = AuditStatus.OK
    error_class = ""
    try:
        await host_gateway(room).flush()
    except Exception as exc:  # best effort: audited, never surfaced
        status, error_class = AuditStatus.ERROR, type(exc).__name__
    await sync_to_async(audit.record)(
        event,
        status=status,
        hashed_user="",
        server="food",
        tool="flush_food_cart",
        error_class=error_class,
    )
