"""Copilot endpoints against the contract (DB-backed; in-memory Swiggy source, scripted LLM)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from campus.models import BreakSlot
from copilot.llm.base import LLMRateLimited
from copilot.llm.router import LLMRouter
from copilot.models import CopilotMessage, CopilotPlan, CopilotPlanItem, PlanStatus
from copilot.services import drop_gateway, factories, retention, turns
from copilot.services.drop_gateway import DropRef, RoomRef
from copilot.tests.fakes import CAMPUS, PG, FakeRestaurant, FakeSource, ScriptedProvider, item
from core.models import User
from core.testing import ApiClient

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("locmem")]
PREFIX = "urn:campus-drop:problem:"


def next_monday() -> date:
    today = turns.ist_today()
    return today + timedelta(days=7 - today.weekday())


class World:
    def __init__(self) -> None:
        self.source = FakeSource()
        self.script: list[Any] = []
        self.providers: list[ScriptedProvider] = []

    def router(self, _user: User) -> LLMRouter:
        if not self.script:
            return LLMRouter([])
        provider = ScriptedProvider("gemini", self.script)
        self.providers.append(provider)
        return LLMRouter([provider])


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()
    monkeypatch.setattr(factories, "source_for", lambda _u: w.source)
    monkeypatch.setattr(factories, "router_for", w.router)
    return w


def body(**kw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "budget_paise": 100_000,
        "lunch_address_id": CAMPUS,
        "week_start": next_monday().isoformat(),
    }
    out.update(kw)
    return out


def create(api: ApiClient, **kw: Any) -> Any:
    return api.post("/copilot/plan", body(**kw))


def problem(resp: Any, status: int, slug: str) -> dict[str, Any]:
    assert resp.status_code == status, resp.content
    data: dict[str, Any] = resp.json()
    assert data["type"] == PREFIX + slug
    return data


# ---------------------------------------------------------------------------------- plan
def test_create_plan_contract_and_invariants(
    signed_in: ApiClient, user: User, world: World
) -> None:
    resp = create(signed_in, dinner_days=[5], dinner_address_id=PG, diet=["veg"])
    assert resp.status_code == 201, resp.content
    assert resp["Cache-Control"] == "no-store"
    plan = resp.json()
    assert plan["mode"] == "fallback" and plan["explanation_source"] == "template"
    assert plan["powered_by_swiggy"] is True and plan["turns_left_today"] == 29
    assert plan["total_paise"] <= plan["budget_paise"]
    assert plan["remaining_paise"] == plan["budget_paise"] - plan["total_paise"]
    assert plan["spend"] == {"planned_paise": plan["total_paise"], "ordered_paise": 0}
    assert "Delivery fees and taxes" in plan["notes"]["price"]
    assert [d["day"] for d in plan["days"]] == list(range(7))
    items = [s["item"] for d in plan["days"] for s in d["slots"]]
    assert len(items) == 6 and all(i["is_veg"] for i in items)
    assert sum(i["price_paise"] for i in items) == plan["total_paise"]
    assert all(i["can_schedule"] is False for i in items)  # user has no section
    db = CopilotPlan.objects.get(pk=plan["id"])
    assert db.total_paise == sum(
        CopilotPlanItem.objects.filter(plan=db).values_list("price_paise", flat=True)
    )
    assert db.expires_at.date() >= db.week_start + timedelta(days=13)

    current = signed_in.get("/copilot/plans/current")
    calls = world.source.stats.menu_pages
    assert current.json()["plan"]["id"] == plan["id"]
    assert world.source.stats.menu_pages == calls  # current never calls Swiggy

    again = create(signed_in)
    assert again.status_code == 201
    assert CopilotPlan.objects.get(pk=plan["id"]).status == PlanStatus.ARCHIVED
    assert again.json()["turns_left_today"] == 28


def test_plan_uses_llm_when_available(signed_in: ApiClient, world: World) -> None:
    world.script = [{"diet": ["jain"]}, {"text": "Simple likely Jain-friendly lunches."}]
    plan = create(signed_in, notes="jain please").json()
    assert plan["mode"] == "ai" and plan["explanation_source"] == "llm"
    assert plan["constraints"]["diet"] == ["jain"]
    labels = [s["item"]["diet_labels"] for d in plan["days"] for s in d["slots"]]
    assert all("likely_jain" in lab for lab in labels)


@pytest.mark.parametrize(
    "bad",
    [
        {"dinner_days": [5]},
        {"week_start": "2026-12-22"},
        {"budget_paise": 9_999},
        {"lunch_days": [5]},
        {"lunch_days": [], "dinner_days": []},
        {"cuisines_like": ["<script>"]},
        {"lunch_address_id": None},
    ],
)
def test_plan_validation(signed_in: ApiClient, world: World, bad: dict[str, Any]) -> None:
    problem(create(signed_in, **bad), 422, "validation-error")


def test_plan_domain_errors(signed_in: ApiClient, world: World) -> None:
    data = problem(create(signed_in, budget_paise=20_000), 422, "budget-infeasible")
    assert data["min_budget_paise"] > 20_000 and len(data["slots"]) == 5
    problem(create(signed_in, lunch_address_id="addr-unknown"), 422, "address-not-found")
    assert signed_in.get("/copilot/plans/current").json() == {"plan": None}


def test_turn_limit(signed_in: ApiClient, world: World, settings) -> None:
    settings.COPILOT_DAILY_TURNS = 2
    assert create(signed_in).json()["turns_left_today"] == 1
    assert create(signed_in).json()["turns_left_today"] == 0
    data = problem(create(signed_in), 429, "copilot-turn-limit")
    assert 0 < data["retry_after_seconds"] <= 86_400
    assert signed_in.get("/copilot/plans/current").json()["plan"]["turns_left_today"] == 0


def test_feature_flag_off_is_404(signed_in: ApiClient, world: World, settings) -> None:
    settings.COPILOT_ENABLED = False
    problem(create(signed_in), 404, "not-found")
    problem(signed_in.get("/copilot/plans/current"), 404, "not-found")


def test_requires_sign_in(api: ApiClient, world: World) -> None:
    api.fetch_csrf()
    problem(create(api), 401, "unauthenticated")


# ---------------------------------------------------------------------------------- swap
def _first_item(plan: dict[str, Any]) -> dict[str, Any]:
    return next(s["item"] for d in plan["days"] for s in d["slots"])


def test_swap(signed_in: ApiClient, world: World, make_other) -> None:
    plan = create(signed_in, budget_paise=120_000).json()
    target = _first_item(plan)
    resp = signed_in.post(f"/copilot/plans/{plan['id']}/items/{target['id']}/swap", {})
    assert resp.status_code == 200, resp.content
    after = resp.json()
    new = _first_item(after)
    assert new["menu_item_id"] != target["menu_item_id"]
    assert after["total_paise"] <= after["budget_paise"]
    assert after["id"] == plan["id"]
    day_ids = [s["item"]["menu_item_id"] for s in after["days"][0]["slots"]]
    assert len(day_ids) == len(set(day_ids))

    url = f"/copilot/plans/{plan['id']}/items/{new['id']}/swap"
    other = make_other()
    problem(other.post(url, {}), 404, "plan-not-found")


def test_swap_without_alternative(signed_in: ApiClient, world: World) -> None:
    world.source = FakeSource([FakeRestaurant("r", "Only One", 0.5, [item("i", "Veg Thali", 120)])])
    plan = create(signed_in, lunch_days=[0]).json()
    target = _first_item(plan)
    url = f"/copilot/plans/{plan['id']}/items/{target['id']}/swap"
    problem(signed_in.post(url, {"preference": "cheaper"}), 409, "swap-no-alternative")


# ---------------------------------------------------------------------------------- chat
def test_chat_unavailable_when_llm_down(signed_in: ApiClient, world: World) -> None:
    data = problem(signed_in.post("/copilot/chat", {"message": "hi"}), 503, "copilot-unavailable")
    assert data["fallback"] == "use_form"
    world.script = [LLMRateLimited("http_429")] * 4
    problem(signed_in.post("/copilot/chat", {"message": "hi"}), 503, "copilot-unavailable")


def test_chat_intents(
    signed_in: ApiClient, user: User, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_limit(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(
        "copilot.api.ratelimit.enforce", no_limit
    )  # 10/min would cut this test short

    def say(message: str, *intents: dict[str, Any]) -> dict[str, Any]:
        world.script = list(intents)
        resp = signed_in.post("/copilot/chat", {"message": message})
        assert resp.status_code == 200, resp.content
        data: dict[str, Any] = resp.json()
        return data

    out = say("plan my week", {"intent": "replan"})
    assert (out["action"], out["plan"]) == ("clarify", None)

    create(signed_in, budget_paise=120_000)
    out = say("set my budget to 1,500 rupees", {"intent": "set_budget", "budget_rupees": 1500})
    assert out["action"] == "budget_changed" and out["plan"]["budget_paise"] == 150_000
    out = say("make it 900", {"intent": "set_budget", "budget_rupees": 2000})
    assert out["action"] == "clarify"  # an amount not in the message is never used
    out = say("budget 50", {"intent": "set_budget", "budget_rupees": 50})
    assert out["action"] == "clarify"
    out = say("swap monday lunch", {"intent": "swap", "day": 0, "slot": "lunch"})
    assert out["action"] == "swapped" and out["plan"] is not None
    out = say("swap sunday dinner", {"intent": "swap", "day": 6, "slot": "dinner"})
    assert out["action"] == "clarify"
    out = say("swap something", {"intent": "swap"})
    assert out["action"] == "clarify"
    out = say("go jain", {"intent": "replan", "changes": {"diet": ["jain"]}})
    assert out["action"] == "replanned" and out["plan"]["constraints"]["diet"] == ["jain"]
    out = say("why?", {"intent": "explain"})
    assert out["action"] == "explained" and out["reply"]
    out = say("order it now", {"intent": "none"})
    assert out["action"] == "none" and "can't place orders" in out["reply"]
    out = say("hmm", {"intent": "clarify", "question": "Do you mean the ₹99 thali?"})
    assert out["reply"] == "Could you tell me which day and meal you mean?"
    out = say("hmm", {"intent": "clarify", "question": "Which day do you mean?"})
    assert out["reply"] == "Which day do you mean?"

    say("reach me at x.y@svkmmumbai.onmicrosoft.com or 9820012345", {"intent": "none"})
    stored = CopilotMessage.objects.filter(user=user, role="user").order_by("-created_at").first()
    assert stored is not None and "svkm" not in stored.content and "98200" not in stored.content
    ttl = stored.expires_at - stored.created_at  # auto_now_add takes its own clock reading
    assert abs(ttl - timedelta(days=7)) < timedelta(seconds=1)
    for provider in world.providers:
        sent = " ".join(m.content for call in provider.calls for m in call)
        assert CAMPUS not in sent and "svkmmumbai" not in sent


def test_chat_with_unknown_plan_id(signed_in: ApiClient, world: World) -> None:
    world.script = [{"intent": "explain"}]
    resp = signed_in.post(
        "/copilot/chat", {"message": "why", "plan_id": "00000000-0000-0000-0000-000000000000"}
    )
    problem(resp, 404, "plan-not-found")


# ---------------------------------------------------------------------------------- schedule
class FakeGateway:
    def __init__(self, joinable: int = 0) -> None:
        self.joinable = joinable
        self.created: list[str] = []
        self.joined: list[str] = []
        self.lines: list[tuple[str, str]] = []

    def drop_open(self, user: User, day: date) -> bool:
        return True

    async def open_drop(self, user: User, day: date) -> DropRef:
        return DropRef("drop-1", day, {"id": "drop-1", "date": day.isoformat()})

    async def joinable_rooms(self, user: User, drop: DropRef, restaurant_id: str) -> list[RoomRef]:
        return [RoomRef(f"room-{n}", f"JOIN{n:02d}") for n in range(self.joinable)]

    async def create_room(
        self, user: User, drop: DropRef, *, restaurant_id: str, address_id: str
    ) -> RoomRef:
        self.created.append(address_id)
        return RoomRef("00000000-0000-0000-0000-0000000000aa", "NEW123")

    async def join_room(self, user: User, code: str) -> RoomRef:
        self.joined.append(code)
        return RoomRef("00000000-0000-0000-0000-0000000000bb", code)

    async def add_line(self, user: User, room: RoomRef, *, menu_item_id: str) -> None:
        self.lines.append((room.code, menu_item_id))


@pytest.fixture
def ready_user(user: User, section) -> User:
    for weekday in range(5):
        BreakSlot.objects.get_or_create(
            section=section, weekday=weekday, defaults={"start_time": "11:30", "end_time": "12:00"}
        )
    user.display_name, user.section = "Student", section
    user.save()
    return user


def test_schedule_lunch(signed_in: ApiClient, ready_user: User, world: World) -> None:
    gw = FakeGateway()
    drop_gateway.set_gateway(gw)
    plan = create(signed_in, dinner_days=[5], dinner_address_id=PG).json()
    assert all(
        s["item"]["can_schedule"] == (s["slot"] == "lunch")
        for d in plan["days"]
        for s in d["slots"]
    )
    lunch = _first_item(plan)
    dinner = plan["days"][5]["slots"][-1]["item"]
    url = f"/copilot/plans/{plan['id']}/schedule-lunch"

    problem(signed_in.post(url, {"item_id": lunch["id"]}), 428, "precondition-required")
    problem(
        signed_in.post(url, {"item_id": lunch["id"]}, **{"Idempotency-Key": "k1"}),
        422,
        "cart-replace-ack-required",
    )
    data = problem(
        signed_in.post(url, {"item_id": dinner["id"]}, **{"Idempotency-Key": "k2"}),
        409,
        "schedule-not-allowed",
    )
    assert data["reason"] == "not_lunch"
    problem(
        signed_in.post(url, {"item_id": lunch["id"], "mode": "join"}, **{"Idempotency-Key": "k3"}),
        422,
        "validation-error",
    )

    req = {"item_id": lunch["id"], "replace_swiggy_cart_ack": True}
    first = signed_in.post(url, req, **{"Idempotency-Key": "k4"})
    assert first.status_code == 201, first.content
    out = first.json()
    assert (out["room_code"], out["created"]) == ("NEW123", True)
    assert out["item"]["scheduled_room_code"] == "NEW123"
    assert "confirm and pay at cut-off" in out["message"]
    assert gw.created == [CAMPUS] and gw.lines == [("NEW123", lunch["menu_item_id"])]
    replay = signed_in.post(url, req, **{"Idempotency-Key": "k4"})
    assert replay.status_code == 201 and replay.json() == out
    assert len(gw.lines) == 1  # replay did not add a second line

    gw.joinable = 1
    second = plan["days"][1]["slots"][0]["item"]
    joined = signed_in.post(url, {"item_id": second["id"]}, **{"Idempotency-Key": "k5"}).json()
    assert (joined["room_code"], joined["created"]) == ("JOIN00", False)
    third = plan["days"][2]["slots"][0]["item"]
    explicit = signed_in.post(
        url,
        {"item_id": third["id"], "mode": "join", "room_code": "abc234"},
        **{"Idempotency-Key": "k6"},
    ).json()
    assert explicit["room_code"] == "ABC234"


def test_schedule_needs_profile_and_gateway(signed_in: ApiClient, user: User, world: World) -> None:
    plan = create(signed_in).json()
    url = f"/copilot/plans/{plan['id']}/schedule-lunch"
    req = {"item_id": _first_item(plan)["id"], "replace_swiggy_cart_ack": True}
    problem(signed_in.post(url, req, **{"Idempotency-Key": "p1"}), 422, "profile-incomplete")


def test_schedule_pending_gateway(signed_in: ApiClient, ready_user: User, world: World) -> None:
    drop_gateway.set_gateway(drop_gateway.PendingDropGateway())  # environments without drop/
    plan = create(signed_in).json()
    url = f"/copilot/plans/{plan['id']}/schedule-lunch"
    req = {"item_id": _first_item(plan)["id"], "replace_swiggy_cart_ack": True}
    data = problem(
        signed_in.post(url, req, **{"Idempotency-Key": "g1"}), 409, "schedule-not-allowed"
    )
    assert data["reason"] == "drops_unavailable"


# ---------------------------------------------------------------------------------- data rules
def test_db_enforces_budget_and_monday(signed_in: ApiClient, world: World) -> None:
    plan = CopilotPlan.objects.get(pk=create(signed_in).json()["id"])
    with pytest.raises(IntegrityError), transaction.atomic():
        CopilotPlan.objects.filter(pk=plan.pk).update(total_paise=plan.budget_paise + 1)
    with pytest.raises(IntegrityError), transaction.atomic():
        CopilotPlan.objects.filter(pk=plan.pk).update(
            week_start=plan.week_start + timedelta(days=1)
        )


def test_retention_and_export(signed_in: ApiClient, user: User, world: World) -> None:
    plan = create(signed_in).json()
    world.script = [{"intent": "none"}]
    signed_in.post("/copilot/chat", {"message": "hello"})
    export = retention.export_for(user)
    assert len(export["plans"]) == 1 and len(export["plans"][0]["items"]) == 5
    assert {m["role"] for m in export["messages"]} == {"user", "assistant"}
    assert retention.purge_expired() == {"copilot_message": 0, "copilot_plan": 0}
    later = timezone.now() + timedelta(days=8)
    assert retention.purge_expired(later)["copilot_message"] == 2
    far = timezone.now() + timedelta(days=30)
    assert retention.purge_expired(far)["copilot_plan"] >= 1
    assert not CopilotPlan.objects.filter(pk=plan["id"]).exists()


@pytest.fixture
def make_other(db: None):
    def _make() -> ApiClient:
        other = User.objects.create_user("other@svkmmumbai.onmicrosoft.com")
        return ApiClient().login(other)

    return _make
