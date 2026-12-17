"""Plan use cases: create (graph), current, swap, and the PlanOut serialiser. No HTTP code.

Invariant: plan.total_paise == Σ items.price_paise ≤ budget_paise (also a DB check).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Literal

from asgiref.sync import sync_to_async
from django.db import transaction
from django.utils import timezone

from copilot import conf
from copilot.domain import Candidate, Constraints, LedgerEntry, Pick, SlotKey
from copilot.errors import PlanNotFound, SwapNoAlternative
from copilot.graph import PlannerDeps, PlanResult, run_plan
from copilot.models import CopilotPlan, CopilotPlanItem, PlanStatus
from copilot.services import diet, drop_gateway, explain, rank, validate
from copilot.services.retrieve import Retrieved, retrieve
from copilot.services.turns import IST, ist_today

if TYPE_CHECKING:
    from collections.abc import Sequence

    from copilot.domain import Ledger, Scored, Slot
    from copilot.llm.router import LLMRouter
    from copilot.services.sources import FoodSource
    from core.models import User

PLAN_TTL = timedelta(days=14)
STALE_AFTER = timedelta(minutes=10)
Preference = Literal["cheaper", "different_restaurant", "any"]


# ---------------------------------------------------------------------------------- dates
def default_week_start(today: date) -> date:
    """This Monday if today is Monday to Wednesday, else next Monday."""
    monday = today - timedelta(days=today.weekday())
    return monday if today.weekday() <= 2 else monday + timedelta(days=7)


def week_end(week_start: date) -> date:
    return week_start + timedelta(days=6)


# ---------------------------------------------------------------------------------- persist
def _item_fields(p: Pick) -> dict[str, Any]:
    c = p.candidate
    return {
        "day": p.key.day,
        "slot": p.key.slot,
        "restaurant_id": c.restaurant_id[:64],
        "restaurant_name": c.restaurant_name[:200],
        "menu_item_id": c.menu_item_id[:64],
        "name": c.name[:200],
        "price_paise": c.price_paise,
        "is_veg": c.is_veg,
        "diet_labels": list(p.labels),
        "source_tool": c.source_tool,
        "price_fetched_at": c.fetched_at,
    }


def persist(user: User, result: PlanResult) -> CopilotPlan:
    """Archive the previous active plan and store this one, in one transaction."""
    c = result.constraints
    if c.week_start is None:  # pragma: no cover - set by the API layer
        raise ValueError("week_start is required")
    total = sum(p.candidate.price_paise for p in result.picks)
    now = timezone.now()
    with transaction.atomic():
        CopilotPlan.objects.filter(user=user, status=PlanStatus.ACTIVE).update(
            status=PlanStatus.ARCHIVED
        )
        plan = CopilotPlan.objects.create(
            user=user,
            week_start=c.week_start,
            status=PlanStatus.ACTIVE,
            mode=result.mode,
            budget_paise=c.budget_paise,
            total_paise=total,
            constraints=c.to_json(),
            lunch_address_id=c.lunch_address_id,
            dinner_address_id=c.dinner_address_id,
            explanation=result.explanation[:1200],
            explanation_source=result.explanation_source,
            generated_at=now,
            expires_at=datetime.combine(c.week_start, time(0), tzinfo=IST) + PLAN_TTL,
        )
        CopilotPlanItem.objects.bulk_create(
            [CopilotPlanItem(plan=plan, **_item_fields(p)) for p in result.picks]
        )
    return plan


def constraints_of(plan: CopilotPlan) -> Constraints:
    raw = plan.constraints or {}
    return Constraints(
        budget_paise=plan.budget_paise,
        diet=tuple(raw.get("diet", [])),
        lunch_days=tuple(raw.get("lunch_days", [])),
        dinner_days=tuple(raw.get("dinner_days", [])),
        cuisines_like=tuple(raw.get("cuisines_like", [])),
        cuisines_avoid=tuple(raw.get("cuisines_avoid", [])),
        lunch_address_id=plan.lunch_address_id,
        dinner_address_id=plan.dinner_address_id,
        week_start=plan.week_start,
    )


# ---------------------------------------------------------------------------------- serialise
def item_out(item: CopilotPlanItem, plan: CopilotPlan, *, can_schedule: bool) -> dict[str, Any]:
    return {
        "id": item.id,
        "day": item.day,
        "date": plan.week_start + timedelta(days=item.day),
        "slot": item.slot,
        "restaurant": {"id": item.restaurant_id, "name": item.restaurant_name},
        "menu_item_id": item.menu_item_id,
        "name": item.name,
        "price_paise": item.price_paise,
        "is_veg": item.is_veg,
        "diet_labels": list(item.diet_labels),
        "price_fetched_at": item.price_fetched_at,
        "scheduled_room_code": item.scheduled_room_code or None,
        "can_schedule": can_schedule,
    }


def can_schedule(user: User, plan: CopilotPlan, item: CopilotPlanItem) -> bool:
    if item.slot != "lunch":
        return False
    day = plan.week_start + timedelta(days=item.day)
    if day < ist_today() or not drop_gateway.has_break(user, item.day):
        return False
    return drop_gateway.get_gateway().drop_open(user, day)


def plan_out(user: User, plan: CopilotPlan, *, turns_left_today: int) -> dict[str, Any]:
    items = list(plan.items.all().order_by("day", "slot"))
    raw = plan.constraints or {}
    lunch_days, dinner_days = set(raw.get("lunch_days", [])), set(raw.get("dinner_days", []))
    by_key = {(i.day, i.slot): i for i in items}
    days = []
    for d in range(7):
        slots = []
        for slot, wanted in (("lunch", lunch_days), ("dinner", dinner_days)):
            if d not in wanted:
                continue
            item = by_key.get((d, slot))
            slots.append(
                {
                    "slot": slot,
                    "item": None
                    if item is None
                    else item_out(item, plan, can_schedule=can_schedule(user, plan, item)),
                }
            )
        days.append({"day": d, "date": plan.week_start + timedelta(days=d), "slots": slots})
    return {
        "id": plan.id,
        "week_start": plan.week_start,
        "status": plan.status,
        "mode": plan.mode,
        "budget_paise": plan.budget_paise,
        "total_paise": plan.total_paise,
        "remaining_paise": plan.budget_paise - plan.total_paise,
        "constraints": {
            "diet": list(raw.get("diet", [])),
            "lunch_days": list(raw.get("lunch_days", [])),
            "dinner_days": list(raw.get("dinner_days", [])),
            "cuisines_like": list(raw.get("cuisines_like", [])),
            "cuisines_avoid": list(raw.get("cuisines_avoid", [])),
        },
        "days": days,
        "explanation": plan.explanation,
        "explanation_source": plan.explanation_source,
        "spend": {
            "planned_paise": plan.total_paise,
            "ordered_paise": drop_gateway.ordered_paise(user, plan.week_start),
        },
        "notes": {"price": diet.PRICE_NOTE, "diet": diet.DIET_NOTE},
        "generated_at": plan.generated_at,
        "turns_left_today": turns_left_today,
        "powered_by_swiggy": True,
    }


# ---------------------------------------------------------------------------------- queries
def get_owned(user: User, plan_id: Any) -> CopilotPlan:
    plan = CopilotPlan.objects.filter(pk=plan_id, user=user).first()
    if plan is None:
        raise PlanNotFound()
    return plan


def current(user: User, today: date | None = None) -> CopilotPlan | None:
    """The active plan whose week includes today or is upcoming."""
    day = today or ist_today()
    return (
        CopilotPlan.objects.filter(
            user=user, status=PlanStatus.ACTIVE, week_start__gte=day - timedelta(days=6)
        )
        .order_by("-created_at")
        .first()
    )


# ---------------------------------------------------------------------------------- create
async def create(
    user: User, c: Constraints, *, source: FoodSource, router: LLMRouter | None
) -> CopilotPlan:
    async def save(result: PlanResult) -> CopilotPlan:
        return await sync_to_async(persist)(user, result)

    _result, plan = await run_plan(c, PlannerDeps(source=source, router=router, persist=save))
    if not isinstance(plan, CopilotPlan):  # pragma: no cover - persist always returns a plan
        raise TypeError("persist did not return a plan")
    return plan


# ---------------------------------------------------------------------------------- swap
def _pick_from_item(item: CopilotPlanItem) -> Pick:
    cand = Candidate(
        restaurant_id=item.restaurant_id,
        restaurant_name=item.restaurant_name,
        menu_item_id=item.menu_item_id,
        name=item.name,
        price_paise=item.price_paise,
        is_veg=item.is_veg,
        category="",
        source_tool=item.source_tool,  # type: ignore[arg-type]
        fetched_at=item.price_fetched_at,
    )
    # Labels are recomputed (validate re-checks them against diet.py).
    return Pick(SlotKey(item.day, item.slot), cand, diet.labels(item.name, item.is_veg))  # type: ignore[arg-type]


def _pref_ok(option: Scored, current: Candidate, preference: Preference) -> bool:
    if preference == "cheaper":
        return option.candidate.price_paise < current.price_paise
    if preference == "different_restaurant":
        return option.candidate.restaurant_id != current.restaurant_id
    return True


def plan_swap(
    picks: Sequence[Pick],
    target: SlotKey,
    ranked: dict[Slot, list[Scored]],
    ledgers: dict[Slot, Ledger],
    c: Constraints,
    *,
    preference: Preference,
    now: datetime,
) -> list[Pick]:
    """Pure swap planning: re-price stale items, replace vanished ones, then pick the best
    alternative for `target` that keeps the whole plan within budget."""
    refreshed: list[Pick] = []
    vanished: list[SlotKey] = []
    for p in picks:
        ledger = ledgers.setdefault(p.key.slot, {})
        entry = ledger.get(p.candidate.key)
        stale = now - p.candidate.fetched_at > STALE_AFTER
        if entry is not None:
            cand = replace(p.candidate, price_paise=entry.price_paise, fetched_at=entry.fetched_at)
            refreshed.append(replace(p, candidate=cand))
        elif not stale:
            # Provenance: the earlier tool result is still within the 10-min window.
            ledger[p.candidate.key] = LedgerEntry(
                p.candidate.price_paise, p.candidate.source_tool, p.candidate.fetched_at
            )
            refreshed.append(p)
        else:
            vanished.append(p.key)
            refreshed.append(p)

    by_key = {p.key: p for p in refreshed}
    current = by_key[target].candidate

    def day_keys(key: SlotKey) -> set[tuple[str, str]]:
        return {p.candidate.key for k, p in by_key.items() if k.day == key.day and k != key}

    for key in vanished:
        if key == target:
            continue
        options = [s for s in ranked.get(key.slot, []) if s.candidate.key not in day_keys(key)]
        if not options:
            raise SwapNoAlternative()
        cheapest = min(options, key=lambda s: (s.candidate.price_paise, rank.sort_key(s)))
        by_key[key] = Pick(key, cheapest.candidate, cheapest.labels)

    others = sum(p.candidate.price_paise for k, p in by_key.items() if k != target)
    exclude = day_keys(target) | {current.key}
    for option in ranked.get(target.slot, []):
        if option.candidate.key in exclude or not _pref_ok(option, current, preference):
            continue
        if others + option.candidate.price_paise > c.budget_paise:
            continue
        by_key[target] = Pick(target, option.candidate, option.labels)
        out = [by_key[k] for k in sorted(by_key)]
        validate.validate(out, ledgers, c)
        return out
    raise SwapNoAlternative()


def _load_for_swap(
    user: User, plan_id: Any, item_id: Any
) -> tuple[CopilotPlan, list[CopilotPlanItem], CopilotPlanItem]:
    plan = get_owned(user, plan_id)
    items = list(plan.items.all())
    target = next((i for i in items if str(i.id) == str(item_id)), None)
    if target is None:
        raise PlanNotFound()
    return plan, items, target


def _save_swap(
    plan: CopilotPlan,
    items: list[CopilotPlanItem],
    picks: list[Pick],
    text: str | None,
    source: str | None,
) -> None:
    by_key = {(i.day, i.slot): i for i in items}
    with transaction.atomic():
        locked = CopilotPlan.objects.select_for_update().get(pk=plan.pk)
        for p in picks:
            item = by_key[(p.key.day, p.key.slot)]
            fields = _item_fields(p)
            changed = item.menu_item_id != p.candidate.menu_item_id or (
                item.restaurant_id != p.candidate.restaurant_id
            )
            for name, value in fields.items():
                setattr(item, name, value)
            if changed:
                item.scheduled_room_id = None
                item.scheduled_room_code = ""
                item.save()
            else:  # leave any schedule mark set while the swap was running
                item.save(update_fields=list(fields))
        locked.total_paise = sum(p.candidate.price_paise for p in picks)
        if text is not None and source is not None:
            locked.explanation = text[:1200]
            locked.explanation_source = source
        locked.generated_at = timezone.now()
        locked.save()


async def swap(
    user: User,
    plan_id: Any,
    item_id: Any,
    *,
    preference: Preference,
    source: FoodSource,
    router: LLMRouter | None,
) -> CopilotPlan:
    plan, items, target_item = await sync_to_async(_load_for_swap)(user, plan_id, item_id)
    c = constraints_of(plan)
    cfg = conf.planner()
    picks = [_pick_from_item(i) for i in items]
    target = SlotKey(target_item.day, target_item.slot)  # type: ignore[arg-type]
    now = timezone.now()
    needed: set[Slot] = {target.slot}
    needed |= {p.key.slot for p in picks if now - p.candidate.fetched_at > STALE_AFTER}
    veg_only = bool({"veg", "jain"} & set(c.diet))
    ranked: dict[Slot, list[Scored]] = {}
    ledgers: dict[Slot, Ledger] = {}
    for slot in sorted(needed):
        got: Retrieved = await retrieve(
            source,
            address_id=c.address_for(slot),
            cuisines_like=c.cuisines_like,
            campus=slot == "lunch",
            cfg=cfg,
            veg_only=veg_only,
        )
        ranked[slot] = rank.rank(got.pool, c, headroom_bp=cfg.headroom_bp)
        ledgers[slot] = got.ledger
    new_picks = plan_swap(picks, target, ranked, ledgers, c, preference=preference, now=now)
    text: str | None = None
    src: str | None = None
    if router is not None and router.available:
        explained = await explain.explain(router, c, new_picks)
        if not explained.llm_down:
            text, src = explained.text, explained.source
    await sync_to_async(_save_swap)(plan, items, new_picks, text, src)
    return await sync_to_async(get_owned)(user, plan.pk)
