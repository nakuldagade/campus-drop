"""Schedule a plan's lunch into my section's drop room (contract M2 #5).

Creates or joins a DRAFT room and adds one line through the M1 rooms service (via the drop
gateway). It **never** syncs, confirms or places: the host confirms and pays at cut-off.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any, Literal

from asgiref.sync import sync_to_async

from copilot.errors import CartReplaceAckRequired, ProfileIncomplete, ScheduleNotAllowed
from copilot.models import CopilotPlanItem
from copilot.services import drop_gateway, plans
from copilot.services.turns import ist_today
from core.errors import ValidationProblem

if TYPE_CHECKING:
    from copilot.models import CopilotPlan
    from copilot.services.drop_gateway import DropGateway, RoomRef
    from core.models import User

Mode = Literal["auto", "join", "create"]
DONE_COPY = "Added to your {day} drop room. You'll confirm and pay at cut-off."
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _load(user: User, plan_id: Any, item_id: Any) -> tuple[CopilotPlan, CopilotPlanItem]:
    plan = plans.get_owned(user, plan_id)
    item = CopilotPlanItem.objects.filter(plan=plan, pk=item_id).first()
    if item is None:
        raise ScheduleNotAllowed("item_not_found", "That meal is not in this plan.")
    return plan, item


def _check(user: User, plan: CopilotPlan, item: CopilotPlanItem) -> None:
    if not user.display_name or user.section_id is None:
        raise ProfileIncomplete()
    if item.slot != "lunch":
        raise ScheduleNotAllowed("not_lunch", "Only lunches can go into a campus drop.")
    if plan.week_start + timedelta(days=item.day) < ist_today():
        raise ScheduleNotAllowed("past_day", "That day has already passed.")
    if not drop_gateway.has_break(user, item.day):
        raise ScheduleNotAllowed("no_break", "Your section has no break that day.")


def _mark(item: CopilotPlanItem, room: RoomRef) -> CopilotPlanItem:
    CopilotPlanItem.objects.filter(pk=item.pk).update(
        scheduled_room_id=room.id, scheduled_room_code=room.code
    )
    item.refresh_from_db()
    return item


async def schedule_lunch(
    user: User,
    plan_id: Any,
    item_id: Any,
    *,
    mode: Mode = "auto",
    room_code: str | None = None,
    replace_swiggy_cart_ack: bool = False,
    gateway: DropGateway | None = None,
) -> dict[str, Any]:
    gw = gateway or drop_gateway.get_gateway()
    plan, item = await sync_to_async(_load)(user, plan_id, item_id)
    await sync_to_async(_check)(user, plan, item)
    day = plan.week_start + timedelta(days=item.day)
    drop = await gw.open_drop(user, day)

    if mode == "join" and not room_code:
        raise ValidationProblem(
            errors=[{"loc": ["body", "room_code"], "msg": "Required to join", "type": "missing"}]
        )
    room: RoomRef | None = None
    created = False
    if mode == "join" and room_code:
        room = await gw.join_room(user, room_code.strip().upper())
    elif mode == "auto":
        rooms = await gw.joinable_rooms(user, drop, item.restaurant_id)
        if len(rooms) == 1:
            room = await gw.join_room(user, rooms[0].code)
    if room is None:
        if not replace_swiggy_cart_ack:
            raise CartReplaceAckRequired()
        if not plan.lunch_address_id:
            raise ScheduleNotAllowed("no_lunch_address", "This plan has no campus address.")
        room = await gw.create_room(
            user, drop, restaurant_id=item.restaurant_id, address_id=plan.lunch_address_id
        )
        created = True
    try:
        await gw.add_line(user, room, menu_item_id=item.menu_item_id)
    except Exception:
        if created:  # do not leave an empty room blocking the host's drop
            await gw.cancel_room(user, room)
        raise
    item = await sync_to_async(_mark)(item, room)
    can = await sync_to_async(plans.can_schedule)(user, plan, item)
    return {
        "room_code": room.code,
        "created": created,
        "drop": drop.summary,
        "item": plans.item_out(item, plan, can_schedule=can),
        "message": DONE_COPY.format(day=DAY_NAMES[item.day]),
    }
