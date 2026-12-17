"""Test data builders for the drop app (plain functions, no factory_boy)."""

from __future__ import annotations

import itertools
import uuid
from datetime import datetime, timedelta
from typing import Any

from django.utils import timezone

from campus.models import BreakSlot, Campus, DropWindow, Gate, PickupPoint, Section
from core.models import User
from drop.models import CartLine, GroupRoom, RoomMember, RoomStatus

_seq = itertools.count(1)


def make_campus(code: str = "DJSCE") -> tuple[Campus, PickupPoint]:
    campus, _ = Campus.objects.get_or_create(
        code=code,
        defaults={
            "name": "SVKM DJSCE (test)",
            "is_demo": True,
            "latitude": "19.107000",
            "longitude": "72.837000",
        },
    )
    gate, _ = Gate.objects.get_or_create(campus=campus, number=1, defaults={"name": "Gate 1"})
    point, _ = PickupPoint.objects.get_or_create(
        campus=campus, name="Gate 1 pickup", defaults={"gate": gate}
    )
    return campus, point


def make_section(
    campus: Campus, code: str = "A1", start: str = "11:30", weekday: int = 0
) -> Section:
    section, _ = Section.objects.get_or_create(
        campus=campus, code=code, defaults={"name": f"Section {code}"}
    )
    BreakSlot.objects.get_or_create(
        section=section,
        weekday=weekday,
        start_time=start,
        defaults={"end_time": f"{int(start[:2]):02d}:59"},
    )
    return section


def make_user(section: Section | None = None, name: str | None = None) -> User:
    n = next(_seq)
    user = User.objects.create_user(f"u{n}-{uuid.uuid4().hex[:6]}@svkmmumbai.onmicrosoft.com")
    user.display_name = name or f"Student {n}"
    user.section = section
    user.save()
    return user


def make_drop(
    campus: Campus,
    point: PickupPoint,
    *,
    cutoff_in: timedelta = timedelta(hours=1),
    target_in: timedelta | None = None,
    sections: list[Section] | None = None,
) -> DropWindow:
    now = timezone.now()
    cutoff = now + cutoff_in
    target = now + (target_in if target_in is not None else cutoff_in + timedelta(minutes=35))
    local = target.astimezone()
    n = next(_seq)
    window = DropWindow.objects.create(
        campus=campus,
        pickup_point=point,
        date=local.date() + timedelta(days=n % 5000),
        break_start=(target - timedelta(minutes=5)).time().replace(microsecond=0),
        delivery_target=target,
        cutoff_at=cutoff,
    )
    if sections:
        window.sections.add(*sections)
    return window


def make_room(
    drop: DropWindow,
    host: User | None,
    *,
    status: str = RoomStatus.DRAFT,
    restaurant_id: str = "rest-1",
    address_id: str = "addr-1",
    **extra: Any,
) -> tuple[GroupRoom, RoomMember | None]:
    from drop.services.rooms import new_invite_code

    needs_lock = status not in {RoomStatus.DRAFT, RoomStatus.CANCELLED}
    needs_pay = status in {RoomStatus.SYNCED, RoomStatus.AWAITING_CONFIRM, RoomStatus.PLACING}
    fields: dict[str, Any] = {
        "drop": drop,
        "host": host,
        "restaurant_id": restaurant_id,
        "restaurant_name": "Fixture Bistro",
        "address_id": address_id,
        "invite_code": new_invite_code(),
        "status": status,
        "cart_replace_ack_at": timezone.now(),
        "locked_at": timezone.now() if needs_lock else None,
        "synced_to_pay_paise": 50000 if needs_pay else None,
    }
    fields.update(extra)
    room = GroupRoom.objects.create(**fields)
    member = (
        RoomMember.objects.create(room=room, user=host, is_host=True) if host is not None else None
    )
    return room, member


def add_line(
    room: GroupRoom,
    member: RoomMember,
    item_id: str = "item-1",
    *,
    name: str = "Fixture Item",
    price: int = 10000,
    qty: int = 1,
) -> CartLine:
    return CartLine.objects.create(
        room=room,
        member=member,
        menu_item_id=item_id,
        name=name,
        unit_price_paise=price,
        quantity=qty,
        is_veg=True,
    )


def at(base: datetime, **delta: float) -> datetime:
    return base + timedelta(**delta)
