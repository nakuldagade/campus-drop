"""Copilot chat (contract M2 #2): the LLM maps a message to one intent from a JSON schema; code
executes it with the same deterministic services as plan and swap. The LLM never produces items
or prices. Messages are stored minimised and expire after 7 days.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Literal

from asgiref.sync import sync_to_async
from django.utils import timezone

from copilot.errors import CopilotUnavailable
from copilot.llm.outputs import ChatIntent
from copilot.llm.prompts import chat_messages
from copilot.models import CopilotMessage, CopilotPlan, MessageRole
from copilot.services import constraints as constraints_svc
from copilot.services import explain_check, plans
from copilot.services.minimise import scrub
from copilot.services.money import format_inr

if TYPE_CHECKING:
    from copilot.llm.router import LLMRouter
    from copilot.services.sources import FoodSource
    from core.models import User

Action = Literal["replanned", "swapped", "budget_changed", "explained", "clarify", "none"]
MESSAGE_TTL = timedelta(days=7)
BUDGET_MIN, BUDGET_MAX = 10_000, 2_000_000
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
NEEDS_PLAN = "Create a plan with the form first, then I can change it here."
NONE_REPLY = (
    "I can build, change, swap or explain meals in your weekly plan within your budget. "
    "I can't place orders or payments."
)
CLARIFY_DEFAULT = "Could you tell me which day and meal you mean?"
_NUMBERS = re.compile(r"\d[\d,]*")


@dataclass
class ChatOutcome:
    reply: str
    action: Action
    plan: CopilotPlan | None


def _store(user: User, plan: CopilotPlan | None, role: str, content: str, intent: str) -> None:
    now = timezone.now()
    CopilotMessage.objects.create(
        user=user,
        plan=plan,
        role=role,
        content=scrub(content),
        intent=intent[:16],
        expires_at=now + MESSAGE_TTL,
    )


def _resolve_plan(user: User, plan_id: Any | None) -> CopilotPlan | None:
    if plan_id is not None:
        return plans.get_owned(user, plan_id)
    return plans.current(user)


def budget_in_message(message: str, rupees: int) -> bool:
    """Guard against an invented budget: the number must be in the user's own words."""
    return any(int(m.replace(",", "")) == rupees for m in _NUMBERS.findall(message))


def _safe_question(question: str | None, plan: CopilotPlan | None) -> str:
    if not question:
        return CLARIFY_DEFAULT
    allowed: set[int] = set()
    if plan is not None:
        allowed = {plan.budget_paise, plan.total_paise, plan.budget_paise - plan.total_paise}
    return question if explain_check.check(question, allowed).ok else CLARIFY_DEFAULT


async def chat(
    user: User,
    message: str,
    *,
    plan_id: Any | None,
    source: FoodSource,
    router: LLMRouter,
) -> ChatOutcome:
    if not router.available:
        raise CopilotUnavailable()
    plan = await sync_to_async(_resolve_plan)(user, plan_id)
    c = plans.constraints_of(plan) if plan is not None else None
    intent, _ = await router.complete_model(
        chat_messages(message, c), ChatIntent, node="chat_intent", max_tokens=300
    )
    await sync_to_async(_store)(user, plan, MessageRole.USER, message, intent.intent)
    outcome = await _execute(user, message, intent, plan, source=source, router=router)
    await sync_to_async(_store)(
        user, outcome.plan or plan, MessageRole.ASSISTANT, outcome.reply, intent.intent
    )
    return outcome


async def _execute(  # noqa: PLR0911 - one early return per intent
    user: User,
    message: str,
    intent: ChatIntent,
    plan: CopilotPlan | None,
    *,
    source: FoodSource,
    router: LLMRouter,
) -> ChatOutcome:
    if intent.intent == "none":
        return ChatOutcome(NONE_REPLY, "none", None)
    if intent.intent == "clarify":
        return ChatOutcome(_safe_question(intent.question, plan), "clarify", None)
    if plan is None:
        return ChatOutcome(NEEDS_PLAN, "clarify", None)
    c = plans.constraints_of(plan)

    if intent.intent == "explain":
        return ChatOutcome(plan.explanation, "explained", plan)

    if intent.intent == "swap":
        if intent.day is None or intent.slot is None:
            return ChatOutcome(CLARIFY_DEFAULT, "clarify", None)
        day, slot = intent.day, intent.slot
        items: list[Any] = await sync_to_async(
            lambda: list(plan.items.filter(day=day, slot=slot).values_list("id", flat=True))
        )()
        if not items:
            return ChatOutcome("That meal is not in your plan.", "clarify", None)
        new = await plans.swap(
            user,
            plan.pk,
            items[0],
            preference=intent.preference or "any",
            source=source,
            router=router,
        )
        reply = f"Swapped your {DAY_NAMES[intent.day]} {intent.slot}."
        return ChatOutcome(reply, "swapped", new)

    if intent.intent == "set_budget":
        rupees = intent.budget_rupees
        if rupees is None or not budget_in_message(message, rupees):
            return ChatOutcome("What weekly budget would you like, in rupees?", "clarify", None)
        paise = rupees * 100
        if not BUDGET_MIN <= paise <= BUDGET_MAX:
            return ChatOutcome(
                "Budgets can be from ₹100 to ₹20,000 a week. What would you like?", "clarify", None
            )
        new_c = replace(c, budget_paise=paise)
        new = await plans.create(user, new_c, source=source, router=router)
        reply = f"I rebuilt your week for a {format_inr(paise)} budget."
        return ChatOutcome(reply, "budget_changed", new)

    # replan
    new_c = constraints_svc.apply_changes(c, intent.changes) if intent.changes else c
    new = await plans.create(user, new_c, source=source, router=router)
    return ChatOutcome("I rebuilt your week with those changes.", "replanned", new)
