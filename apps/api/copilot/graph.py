"""The Copilot planner as a LangGraph StateGraph (ADR 0019). No checkpointer: each run is stateless.

parse_constraints (LLM, only with notes) → retrieve (code) → rank (code) → assemble (code)
→ explain (LLM, template fallback) → validate (code, hard gate) → present (persist callback)

The LLM never chooses items or prices. Domain errors (budget-infeasible, no-candidates, swiggy-*)
propagate out of `run_plan` unchanged.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph

from copilot import conf
from copilot.domain import Constraints, Ledger, Pick, Scored, Slot
from copilot.errors import AddressNotFound, CopilotUnavailable
from copilot.llm.outputs import ParsedConstraints
from copilot.llm.prompts import parse_messages
from copilot.llm.router import LLMRouter
from copilot.services import assemble as assemble_svc
from copilot.services import constraints as constraints_svc
from copilot.services import rank as rank_svc
from copilot.services import validate as validate_svc
from copilot.services.explain import explain as explain_svc
from copilot.services.retrieve import Retrieved, retrieve
from copilot.services.sources import FoodSource

logger = structlog.get_logger("copilot.graph")


@dataclass
class PlanResult:
    constraints: Constraints
    picks: list[Pick]
    ledgers: dict[Slot, Ledger]
    explanation: str
    explanation_source: Literal["llm", "template"]
    mode: Literal["ai", "fallback"]
    notes_used: bool = False
    explanation_rejected: str = ""
    timings_ms: dict[str, int] = field(default_factory=dict)


Persist = Callable[[PlanResult], Awaitable[Any]]


class PlanState(TypedDict, total=False):
    constraints: Constraints
    llm_down: bool
    notes_used: bool
    retrieved: dict[Slot, Retrieved]
    ranked: dict[Slot, list[Scored]]
    picks: list[Pick]
    explanation: str
    explanation_source: Literal["llm", "template"]
    explanation_rejected: str
    result: PlanResult
    persisted: Any


@dataclass
class PlannerDeps:
    source: FoodSource
    router: LLMRouter | None
    persist: Persist | None = None
    check_addresses: bool = True


def build_graph(deps: PlannerDeps) -> Any:
    cfg = conf.planner()

    async def parse_constraints(state: PlanState) -> PlanState:
        c = state["constraints"]
        router = deps.router
        if router is None or not router.available:
            return {"llm_down": True, "notes_used": False}
        if not c.notes:
            return {"llm_down": False, "notes_used": False}
        try:
            parsed, _ = await router.complete_model(
                parse_messages(c.notes), ParsedConstraints, node="parse_constraints"
            )
        except CopilotUnavailable:
            return {"llm_down": True, "notes_used": False}  # ignore notes, keep planning
        return {
            "constraints": constraints_svc.merge_parsed(c, parsed),
            "llm_down": False,
            "notes_used": True,
        }

    async def retrieve_node(state: PlanState) -> PlanState:
        c = state["constraints"]
        needed: dict[Slot, str] = {}
        if c.lunch_days:
            needed["lunch"] = c.lunch_address_id
        if c.dinner_days:
            needed["dinner"] = c.dinner_address_id
        if deps.check_addresses and needed:
            known = await deps.source.address_ids()
            if any(not addr or addr not in known for addr in needed.values()):
                raise AddressNotFound()
        veg_only = bool({"veg", "jain"} & set(c.diet))
        out: dict[Slot, Retrieved] = {}
        for slot, address in needed.items():
            out[slot] = await retrieve(
                deps.source,
                address_id=address,
                cuisines_like=c.cuisines_like,
                campus=slot == "lunch",
                cfg=cfg,
                veg_only=veg_only,
            )
        return {"retrieved": out}

    async def rank_node(state: PlanState) -> PlanState:
        c = state["constraints"]
        ranked = {
            slot: rank_svc.rank(r.pool, c, headroom_bp=cfg.headroom_bp)
            for slot, r in state["retrieved"].items()
        }
        return {"ranked": ranked}

    async def assemble_node(state: PlanState) -> PlanState:
        c = state["constraints"]
        picks = assemble_svc.assemble(
            c.slots(), state["ranked"], budget_paise=c.budget_paise, headroom_bp=cfg.headroom_bp
        )
        return {"picks": picks}

    async def explain_node(state: PlanState) -> PlanState:
        explained = await explain_svc(
            deps.router, state["constraints"], state["picks"], skip_llm=state.get("llm_down", False)
        )
        return {
            "explanation": explained.text,
            "explanation_source": explained.source,
            "explanation_rejected": explained.rejected,
            "llm_down": state.get("llm_down", False) or explained.llm_down,
        }

    async def validate_node(state: PlanState) -> PlanState:
        c = state["constraints"]
        ledgers = {slot: r.ledger for slot, r in state["retrieved"].items()}
        validate_svc.validate(state["picks"], ledgers, c)
        result = PlanResult(
            constraints=c,
            picks=state["picks"],
            ledgers=ledgers,
            explanation=state["explanation"],
            explanation_source=state["explanation_source"],
            mode="fallback" if state.get("llm_down") else "ai",
            notes_used=state.get("notes_used", False),
            explanation_rejected=state.get("explanation_rejected", ""),
        )
        return {"result": result}

    async def present_node(state: PlanState) -> PlanState:
        if deps.persist is None:
            return {}
        return {"persisted": await deps.persist(state["result"])}

    graph: StateGraph[PlanState] = StateGraph(PlanState)
    nodes: list[tuple[str, Callable[[PlanState], Awaitable[PlanState]]]] = [
        ("parse_constraints", parse_constraints),
        ("retrieve", retrieve_node),
        ("rank", rank_node),
        ("assemble", assemble_node),
        ("explain", explain_node),
        ("validate", validate_node),
        ("present", present_node),
    ]
    previous = START
    for name, fn in nodes:
        graph.add_node(name, fn)  # type: ignore[call-overload]  # async node; stubs infer poorly
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()


async def run_plan(c: Constraints, deps: PlannerDeps) -> tuple[PlanResult, Any]:
    """Run the graph. Returns the validated result and whatever `persist` returned."""
    app = build_graph(deps)
    final = await app.ainvoke({"constraints": c})
    return final["result"], final.get("persisted")
