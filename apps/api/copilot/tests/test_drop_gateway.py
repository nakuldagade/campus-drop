"""RoomsServiceGateway against the real M1 services (campus drops, drop rooms) and the fake MCP.

Scheduling a planned lunch creates or joins a DRAFT room and adds one line priced from the
menu cache. It never syncs, confirms or places: the room stays DRAFT and no order tool is called.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from campus.models import BreakSlot, DropWindow, Section
from campus.services import drops
from copilot.errors import ScheduleNotAllowed
from copilot.models import CopilotPlan, CopilotPlanItem
from copilot.services import drop_gateway, turns
from copilot.services.drop_gateway import DropRef, RoomsServiceGateway
from core.models import AuditEvent, User
from core.testing import ApiClient
from drop.errors import DropNotOpen
from drop.models import CartLine, GroupRoom, RoomStatus
from drop.tests.factories import make_campus, make_user
from swiggy.tests.conftest import (  # noqa: F401 - re-exported pytest fixtures
    Fake,
    _run_sync_mode,
    connect,
    fake,
    fake_server,
    swiggy_settings,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("locmem")]

ADDRESS = "addr-fixture-campus-gate1"
RESTAURANT = "rest-fx-biryani"
VEG = "item-fx-veg-biryani"  # Rs 199 in the fake catalogue
ORDER_TOOLS = {"place_food_order", "update_food_cart", "flush_food_cart"}


def next_monday() -> date:
    today = turns.ist_today()
    return today + timedelta(days=7 - today.weekday())


def weekday_section(code: str = "C1") -> Section:
    campus, _ = make_campus()
    section, _ = Section.objects.get_or_create(
        campus=campus, code=code, defaults={"name": f"Section {code}"}
    )
    for weekday in range(5):
        BreakSlot.objects.get_or_create(
            section=section, weekday=weekday, defaults={"start_time": "11:30", "end_time": "12:00"}
        )
    return section


def student(section: Section | None, name: str) -> User:
    return make_user(section, name)


def plan_with_lunch(user: User, day: int = 0) -> tuple[CopilotPlan, CopilotPlanItem]:
    now = timezone.now()
    plan = CopilotPlan.objects.create(
        user=user,
        week_start=next_monday(),
        mode="fallback",
        budget_paise=100_000,
        total_paise=19_900,
        constraints={"lunch_days": [day], "dinner_days": []},
        lunch_address_id=ADDRESS,
        explanation="One lunch.",
        explanation_source="template",
        generated_at=now,
        expires_at=now + timedelta(days=14),
    )
    item = CopilotPlanItem.objects.create(
        plan=plan,
        day=day,
        slot="lunch",
        restaurant_id=RESTAURANT,
        restaurant_name="Fixture Biryani",
        menu_item_id=VEG,
        name="Veg Biryani",
        price_paise=19_900,
        is_veg=True,
        source_tool="get_restaurant_menu",
        price_fetched_at=now,
    )
    return plan, item


def schedule(api: ApiClient, plan: CopilotPlan, item: CopilotPlanItem, key: str) -> Any:
    return api.post(
        f"/copilot/plans/{plan.pk}/schedule-lunch",
        {"item_id": str(item.pk), "replace_swiggy_cart_ack": True},
        **{"Idempotency-Key": key},
    )


def tools_called() -> set[str]:
    return set(AuditEvent.objects.values_list("tool", flat=True))


def test_gateway_is_the_rooms_service_when_drop_is_installed() -> None:
    assert isinstance(drop_gateway.get_gateway(), RoomsServiceGateway)


def test_schedule_creates_then_joins_a_real_draft_room(fake: Fake) -> None:  # noqa: F811
    section = weekday_section()
    host = student(section, "Host Student")
    member = student(section, "Member Student")
    connect(host)
    host_plan, host_item = plan_with_lunch(host)
    member_plan, member_item = plan_with_lunch(member)
    gateway = RoomsServiceGateway()
    monday = next_monday()
    assert gateway.drop_open(host, monday)  # no window yet: a future day with a break opens

    first = schedule(ApiClient().login(host), host_plan, host_item, "gw-1")
    assert first.status_code == 201, first.content
    out = first.json()
    assert out["created"] is True
    assert out["drop"]["date"] == monday.isoformat()
    assert out["item"]["scheduled_room_code"] == out["room_code"]
    room = GroupRoom.objects.get(invite_code=out["room_code"])
    assert (room.status, room.host_id, room.restaurant_id) == (
        RoomStatus.DRAFT,
        host.pk,
        RESTAURANT,
    )
    assert room.address_id == ADDRESS and str(room.drop.date) == monday.isoformat()
    line = CartLine.objects.get(room=room, member__user=host)
    assert (line.menu_item_id, line.quantity, line.unit_price_paise) == (VEG, 1, 19_900)
    assert gateway.drop_open(host, monday)  # the window now exists and is open

    # The member's auto mode finds the single joinable room and joins it.
    second = schedule(ApiClient().login(member), member_plan, member_item, "gw-2")
    assert second.status_code == 201, second.content
    assert (second.json()["room_code"], second.json()["created"]) == (room.invite_code, False)
    assert CartLine.objects.filter(room=room).count() == 2

    # Adding the same dish again increments my line, keeping the M1 version check.
    ref = drop_gateway.RoomRef(str(room.pk), room.invite_code)
    async_to_sync(gateway.add_line)(member, ref, menu_item_id=VEG)
    assert CartLine.objects.get(room=room, member__user=member).quantity == 2

    refs = async_to_sync(gateway.joinable_rooms)(
        host, DropRef(str(room.drop_id), monday), RESTAURANT
    )
    assert [r.code for r in refs] == [room.invite_code]

    room.refresh_from_db()
    assert room.status == RoomStatus.DRAFT  # never synced, confirmed or placed
    assert not tools_called() & ORDER_TOOLS


def test_open_drop_refuses_closed_windows_and_missing_breaks() -> None:
    section = weekday_section("C2")
    user = student(section, "Late Student")
    gateway = RoomsServiceGateway()
    monday = next_monday()
    campus, point = section.campus, make_campus()[1]
    past = timezone.now() - timedelta(hours=2)
    window = DropWindow.objects.create(
        campus=campus,
        pickup_point=point,
        date=monday,
        break_start="11:30",
        delivery_target=past + timedelta(minutes=30),
        cutoff_at=past,
    )
    window.sections.add(section)
    assert drops.phase(window) != "open"
    assert gateway.drop_open(user, monday) is False
    with pytest.raises(DropNotOpen):
        async_to_sync(gateway.open_drop)(user, monday)

    saturday = monday + timedelta(days=5)
    with pytest.raises(ScheduleNotAllowed) as excinfo:
        async_to_sync(gateway.open_drop)(user, saturday)
    assert excinfo.value.reason == "no_break"

    nobody = student(None, "No Section")
    assert gateway.drop_open(nobody, monday) is False
    with pytest.raises(ScheduleNotAllowed):
        async_to_sync(gateway.open_drop)(nobody, monday)
    assert gateway.drop_open(user, monday + timedelta(days=1)) is True
    assert (
        async_to_sync(gateway.joinable_rooms)(user, DropRef(str(uuid.uuid4()), monday), "x") == []
    )
