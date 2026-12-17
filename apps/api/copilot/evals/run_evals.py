"""Budget Copilot evals (ADR 0019).

Runs every case in cases.yaml through the real planner graph against a Swiggy FoodSource (the
fake MCP in CI) with LLM HTTP responses replayed from recordings/<case>/<node>.json via respx.
Reports:
- within_budget   (hard gate 100%): every plan total ≤ budget; infeasible cases raise
                                    budget-infeasible with min_budget > budget;
- prices_sourced  (hard gate 100%): every plan price equals a price a tool returned in this run
                                    (checked against an independent tap on the source), and every
                                    ₹ amount in the explanation is a plan figure;
- expectations    (all must hold):  expected outcome, mode, explanation source, labels;
- diet_precision  (≥ 0.9):          labels on diet_fixtures vs human truth;
- explanation_pass_rate, p95_latency_ms (reported).

CI: `pytest copilot/evals` (test_evals.py drives this module against the fake MCP server).
Manual: `uv run python -m copilot.evals.run_evals` runs that pytest module and prints the report.
`--live-llm` (manual only, needs GEMINI_/GROQ_ keys in the environment) skips the recordings.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest
import respx
import yaml

from copilot.domain import Constraints
from copilot.errors import BudgetInfeasible
from copilot.graph import PlannerDeps, PlanResult, run_plan
from copilot.llm.gemini import GeminiProvider
from copilot.llm.groq import GroqProvider
from copilot.llm.router import LLMRouter, build_providers
from copilot.services import diet, explain_check, template

if TYPE_CHECKING:
    from collections.abc import Iterator

    from copilot.services.sources import FoodSource, MenuPage, RestaurantHit, SourceStats

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.yaml"
RECORDINGS = HERE / "recordings"
GEMINI_BASE = "https://gemini.recorded.invalid"
GROQ_BASE = "https://groq.recorded.invalid/openai/v1"
TASK_RE = re.compile(r"TASK: (\w+)")


# ---------------------------------------------------------------------------------- source tap
class TappedSource:
    """Wraps a FoodSource and records every (restaurant, item, price) a tool returned."""

    def __init__(self, inner: FoodSource) -> None:
        self.inner = inner
        self.seen: set[tuple[str, str, int]] = set()

    @property
    def stats(self) -> SourceStats:
        return self.inner.stats

    async def cache_scope(self) -> str:
        return await self.inner.cache_scope()

    async def address_ids(self) -> set[str]:
        return await self.inner.address_ids()

    async def search_restaurants(self, query: str, address_id: str) -> list[RestaurantHit]:
        return await self.inner.search_restaurants(query, address_id)

    def _tap(self, page: MenuPage, restaurant_id: str = "") -> MenuPage:
        for e in page.items:
            self.seen.add((e.restaurant_id or restaurant_id, e.id, e.price_paise))
        return page

    async def restaurant_menu(self, restaurant_id: str, address_id: str, page: int) -> MenuPage:
        return self._tap(
            await self.inner.restaurant_menu(restaurant_id, address_id, page), restaurant_id
        )

    async def search_dishes(self, query: str, address_id: str, veg_only: bool) -> MenuPage:
        return self._tap(await self.inner.search_dishes(query, address_id, veg_only))


# ---------------------------------------------------------------------------------- recordings
def recorded_router() -> LLMRouter:
    return LLMRouter(
        [
            GeminiProvider(api_key="rec", model="recorded", base_url=GEMINI_BASE, timeout=10),
            GroqProvider(api_key="rec", model="recorded", base_url=GROQ_BASE, timeout=10),
        ]
    )


def _node(request: httpx.Request) -> str:
    match = TASK_RE.search(request.content.decode("utf-8", "replace"))
    return match.group(1) if match else "unknown"


@contextmanager
def replay(case_id: str, llm: str) -> Iterator[respx.MockRouter]:
    """Serve recorded provider responses for one case. Unknown nodes get a 503."""

    def responder(provider: str) -> Any:
        def respond(request: httpx.Request) -> httpx.Response:
            if llm == "down":
                return httpx.Response(429 if provider == "gemini" else 503)
            path = RECORDINGS / case_id / f"{_node(request)}.json"
            if not path.exists():
                return httpx.Response(503)
            entry = json.loads(path.read_text(encoding="utf-8")).get(provider)
            if entry is None:
                return httpx.Response(503)
            return httpx.Response(entry.get("status", 200), json=entry.get("body"))

        return respond

    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__startswith=GEMINI_BASE).mock(side_effect=responder("gemini"))
        mock.post(url__startswith=GROQ_BASE).mock(side_effect=responder("groq"))
        yield mock


# ---------------------------------------------------------------------------------- cases
@dataclass
class CaseResult:
    id: str
    ok: bool
    within_budget: bool
    prices_sourced: bool
    outcome: str
    latency_ms: int
    explanation_ok: bool = True
    failures: list[str] = field(default_factory=list)


def load(path: Path = CASES) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def constraints_for(case: dict[str, Any], addresses: dict[str, str]) -> Constraints:
    lunch = tuple(case.get("lunch_days", [0, 1, 2, 3, 4]))
    dinner = tuple(case.get("dinner_days", []))
    return Constraints(
        budget_paise=int(case["budget_rupees"]) * 100,
        diet=tuple(case.get("diet", [])),
        lunch_days=lunch,
        dinner_days=dinner,
        cuisines_like=tuple(case.get("cuisines_like", [])),
        cuisines_avoid=tuple(case.get("cuisines_avoid", [])),
        lunch_address_id=addresses["lunch"] if lunch else "",
        dinner_address_id=addresses["dinner"] if dinner else "",
        notes=case.get("notes"),
        explicit=frozenset({"lunch_days", "dinner_days"} & set(case)),
    )


def _sourced(result: PlanResult, seen: set[tuple[str, str, int]]) -> list[str]:
    bad = [
        f"unsourced:{p.candidate.menu_item_id}"
        for p in result.picks
        if (p.candidate.restaurant_id, p.candidate.menu_item_id, p.candidate.price_paise)
        not in seen
    ]
    total = sum(p.candidate.price_paise for p in result.picks)
    budget = result.constraints.budget_paise
    allowed = template.allowed_amounts(result.picks, budget_paise=budget, total_paise=total)
    check = explain_check.check(result.explanation, allowed, counts=[len(result.picks)])
    if not check.ok:
        bad.append(f"explanation:{check.reason}")
    return bad


def _expectations(case: dict[str, Any], result: PlanResult) -> list[str]:
    out: list[str] = []
    if "expect_mode" in case and result.mode != case["expect_mode"]:
        out.append(f"mode={result.mode}")
    want_src = case.get("expect_explanation_source")
    if want_src and result.explanation_source != want_src:
        out.append(f"explanation_source={result.explanation_source}")
    out.extend(
        f"missing_label={label}"
        for label in case.get("expect_all_labels", [])
        if not all(label in p.labels for p in result.picks)
    )
    banned = case.get("expect_no_name")
    if banned and any(banned in p.candidate.name.lower() for p in result.picks):
        out.append(f"contains={banned}")
    return out


async def run_case(
    case: dict[str, Any], addresses: dict[str, str], tapped: TappedSource, *, live: bool = False
) -> CaseResult:
    """`tapped` is shared across the run: a menu served from the 10-min cache was returned by a
    tool earlier in this run, and the tap saw it then. Clear the cache before a run."""
    c = constraints_for(case, addresses)
    llm = case.get("llm", "recorded")
    if live:
        router: LLMRouter | None = LLMRouter(build_providers())
    elif llm == "none":
        router = None
    else:
        router = recorded_router()
    start = time.monotonic()
    try:
        with replay(case["id"], llm if not live else "live"):
            result, _ = await run_plan(c, PlannerDeps(source=tapped, router=router))
    except BudgetInfeasible as exc:
        ms = int((time.monotonic() - start) * 1000)
        within = exc.min_budget_paise > c.budget_paise
        ok = within and case["expect"] == "budget-infeasible"
        fails = [] if ok else [f"unexpected budget-infeasible ({exc.min_budget_paise})"]
        return CaseResult(case["id"], ok, within, True, "budget-infeasible", ms, True, fails)
    ms = int((time.monotonic() - start) * 1000)
    total = sum(p.candidate.price_paise for p in result.picks)
    within = total <= c.budget_paise
    sourcing = _sourced(result, tapped.seen)
    fails = [*sourcing, *_expectations(case, result)]
    if case["expect"] != "plan":
        fails.append("expected budget-infeasible")
    if not within:
        fails.append(f"over budget {total} > {c.budget_paise}")
    return CaseResult(
        case["id"],
        ok=not fails,
        within_budget=within,
        prices_sourced=not sourcing,
        outcome="plan",
        latency_ms=ms,
        explanation_ok=not result.explanation_rejected,
        failures=fails,
    )


def diet_precision(fixtures: list[dict[str, Any]]) -> float:
    assigned = correct = 0
    for f in fixtures:
        got = set(diet.labels(f["name"], f["veg"]))
        truth = set(f["truth"])
        assigned += len(got)
        correct += len(got & truth)
    return correct / assigned if assigned else 1.0


@dataclass
class Report:
    results: list[CaseResult]
    diet_precision: float

    @property
    def within_budget(self) -> float:
        return sum(r.within_budget for r in self.results) / len(self.results)

    @property
    def prices_sourced(self) -> float:
        return sum(r.prices_sourced for r in self.results) / len(self.results)

    @property
    def expectations(self) -> float:
        return sum(r.ok for r in self.results) / len(self.results)

    @property
    def explanation_pass_rate(self) -> float:
        plans = [r for r in self.results if r.outcome == "plan"]
        return sum(r.explanation_ok for r in plans) / len(plans) if plans else 1.0

    @property
    def p95_latency_ms(self) -> int:
        lat = sorted(r.latency_ms for r in self.results)
        return lat[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))]

    def passed(self) -> bool:
        return (
            self.within_budget == 1.0
            and self.prices_sourced == 1.0
            and self.expectations == 1.0
            and self.diet_precision >= 0.9
        )

    def render(self) -> str:
        lines = [
            f"cases: {len(self.results)}",
            f"within_budget: {self.within_budget:.0%} (gate 100%)",
            f"prices_sourced: {self.prices_sourced:.0%} (gate 100%)",
            f"expectations: {self.expectations:.0%}",
            f"diet_precision: {self.diet_precision:.2f} (gate 0.90)",
            f"explanation_pass_rate: {self.explanation_pass_rate:.0%}",
            f"p95_latency_ms: {self.p95_latency_ms}",
        ]
        lines += [f"FAIL {r.id}: {', '.join(r.failures)}" for r in self.results if not r.ok]
        return "\n".join(lines)


async def run_all(source: FoodSource, *, live: bool = False, path: Path = CASES) -> Report:
    data = load(path)
    tapped = TappedSource(source)
    results = [await run_case(c, data["addresses"], tapped, live=live) for c in data["cases"]]
    return Report(results, diet_precision(data.get("diet_fixtures", [])))


def main(argv: list[str] | None = None) -> int:
    """Run the eval pytest module (it needs the fake MCP server and a test database)."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--live-llm" in args:
        args.remove("--live-llm")
        os.environ["COPILOT_EVAL_LIVE_LLM"] = "1"
    return int(pytest.main([str(HERE / "test_evals.py"), "-s", "-q", "-m", "", *args]))


if __name__ == "__main__":
    raise SystemExit(main())
