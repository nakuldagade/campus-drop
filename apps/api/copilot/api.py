"""Copilot router (docs/api-contract-m2.md). Thin handlers; logic lives in copilot.services.

Mounted only when COPILOT_ENABLED; each handler also re-checks the flag (404 not-found when off).
No handler calls a cart, coupon or placement tool.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from asgiref.sync import sync_to_async
from django.http import HttpRequest, HttpResponse
from ninja import Router, Status

from copilot import conf
from copilot.domain import Constraints
from copilot.errors import PreconditionRequired
from copilot.schemas import (
    ChatIn,
    ChatOut,
    CurrentPlanOut,
    PlanIn,
    PlanOut,
    ScheduleIn,
    ScheduleOut,
    SwapIn,
)
from copilot.services import chat as chat_svc
from copilot.services import factories, plans, schedule, turns
from copilot.services.constraints import clean_diet
from core import ratelimit
from core.auth import SessionAuth
from core.errors import NotFound
from core.schemas import ProblemOut
from core.services import idempotency

if TYPE_CHECKING:
    from copilot.models import CopilotPlan
    from core.models import User

router = Router(tags=["copilot"])
auth = SessionAuth()

P = {401: ProblemOut, 404: ProblemOut, 409: ProblemOut, 422: ProblemOut, 429: ProblemOut}
ALL_P = {**P, 412: ProblemOut, 428: ProblemOut, 502: ProblemOut, 503: ProblemOut, 504: ProblemOut}


def _user(request: HttpRequest) -> User:
    return cast("User", request.auth)  # type: ignore[attr-defined]


def _enabled() -> None:
    if not conf.enabled():
        raise NotFound()


def _no_store(response: HttpResponse) -> None:
    response["Cache-Control"] = "no-store"


def _out(user: User, plan: CopilotPlan, left: int) -> dict[str, Any]:
    return plans.plan_out(user, plan, turns_left_today=left)


def constraints_from(payload: PlanIn, user: User) -> Constraints:
    sent = payload.model_fields_set
    diet = payload.diet if payload.diet is not None else list(user.diet_preferences)
    week_start = payload.week_start or plans.default_week_start(turns.ist_today())
    return Constraints(
        budget_paise=payload.budget_paise,
        diet=clean_diet(diet),
        lunch_days=tuple(payload.lunch_days if payload.lunch_days is not None else range(5)),
        dinner_days=tuple(payload.dinner_days or ()),
        cuisines_like=tuple(c.lower() for c in payload.cuisines_like),
        cuisines_avoid=tuple(c.lower() for c in payload.cuisines_avoid),
        lunch_address_id=payload.lunch_address_id or "",
        dinner_address_id=payload.dinner_address_id or "",
        week_start=week_start,
        notes=(payload.notes or "").strip() or None,
        explicit=frozenset(
            k for k in ("diet", "lunch_days", "dinner_days") if k in sent and getattr(payload, k)
        )
        | frozenset(k for k in ("lunch_days", "dinner_days") if k in sent),
    )


@router.post(
    "/plan",
    auth=auth,
    response={201: PlanOut, **ALL_P},
    summary="Build a weekly meal plan within budget (never orders)",
    operation_id="copilot_plan_create",
)
async def copilot_plan_create(
    request: HttpRequest, response: HttpResponse, payload: PlanIn
) -> Status[dict[str, Any]]:
    _enabled()
    user = _user(request)
    await ratelimit.enforce(request, "copilot-plan", "6/m", per="user")
    left = await sync_to_async(turns.consume)(user)
    c = constraints_from(payload, user)
    plan = await plans.create(
        user, c, source=factories.source_for(user), router=factories.router_for(user)
    )
    _no_store(response)
    return Status(201, await sync_to_async(_out)(user, plan, left))


@router.post(
    "/chat",
    auth=auth,
    response={200: ChatOut, **ALL_P},
    summary="Change, swap or explain the plan in plain words",
    operation_id="copilot_chat",
)
async def copilot_chat(
    request: HttpRequest, response: HttpResponse, payload: ChatIn
) -> dict[str, Any]:
    _enabled()
    user = _user(request)
    await ratelimit.enforce(request, "copilot-chat", "10/m", per="user")
    left = await sync_to_async(turns.consume)(user)
    outcome = await chat_svc.chat(
        user,
        payload.message,
        plan_id=payload.plan_id,
        source=factories.source_for(user),
        router=factories.router_for(user),
    )
    plan = await sync_to_async(_out)(user, outcome.plan, left) if outcome.plan is not None else None
    _no_store(response)
    return {
        "reply": outcome.reply,
        "action": outcome.action,
        "plan": plan,
        "turns_left_today": left,
    }


@router.get(
    "/plans/current",
    auth=auth,
    response={200: CurrentPlanOut, 401: ProblemOut, 404: ProblemOut, 429: ProblemOut},
    summary="The active plan for this or next week (no Swiggy calls)",
    operation_id="copilot_plan_current",
)
async def copilot_plan_current(request: HttpRequest, response: HttpResponse) -> dict[str, Any]:
    _enabled()
    user = _user(request)
    await ratelimit.enforce(request, "copilot-current", "60/m", per="user")

    def work() -> dict[str, Any]:
        plan = plans.current(user)
        return {"plan": None if plan is None else _out(user, plan, turns.left(user))}

    _no_store(response)
    return await sync_to_async(work)()


@router.post(
    "/plans/{plan_id}/items/{item_id}/swap",
    auth=auth,
    response={200: PlanOut, **ALL_P},
    summary="Swap one meal for another within budget and diet",
    operation_id="copilot_plan_swap",
)
async def copilot_plan_swap(
    request: HttpRequest, response: HttpResponse, plan_id: UUID, item_id: UUID, payload: SwapIn
) -> dict[str, Any]:
    _enabled()
    user = _user(request)
    await ratelimit.enforce(request, "copilot-swap", "10/m", per="user")
    await sync_to_async(plans.get_owned)(user, plan_id)  # 404 before spending a turn
    left = await sync_to_async(turns.consume)(user)
    plan = await plans.swap(
        user,
        plan_id,
        item_id,
        preference=payload.preference,
        source=factories.source_for(user),
        router=factories.router_for(user),
    )
    _no_store(response)
    return await sync_to_async(_out)(user, plan, left)


@router.post(
    "/plans/{plan_id}/schedule-lunch",
    auth=auth,
    response={201: ScheduleOut, **ALL_P},
    summary="Add a planned lunch to my section's drop room (create or join; never places)",
    operation_id="copilot_plan_schedule_lunch",
)
async def copilot_plan_schedule_lunch(
    request: HttpRequest,
    response: HttpResponse,
    plan_id: UUID,
    payload: ScheduleIn,
) -> Status[dict[str, Any]]:
    _enabled()
    user = _user(request)
    await ratelimit.enforce(request, "copilot-schedule", "10/m", per="user")
    idempotency_key = request.headers.get("Idempotency-Key")  # required (contract M2 #5)
    if not idempotency_key:
        raise PreconditionRequired()
    body = payload.model_dump(mode="json")
    outcome = await sync_to_async(idempotency.begin)(
        user, idempotency_key, "POST", request.path, body
    )
    _no_store(response)
    if outcome.replay:
        return Status(outcome.status or 201, outcome.body)
    try:
        result = await schedule.schedule_lunch(
            user,
            plan_id,
            payload.item_id,
            mode=payload.mode,
            room_code=payload.room_code,
            replace_swiggy_cart_ack=bool(payload.replace_swiggy_cart_ack),
        )
    except Exception:
        await sync_to_async(idempotency.abandon)(outcome.record)
        raise
    stored = ScheduleOut.model_validate(result).model_dump(mode="json")
    await sync_to_async(idempotency.complete)(outcome.record, 201, stored)
    return Status(201, stored)
