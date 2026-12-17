"""Ranking and assembly: total ≤ budget always (hypothesis), infeasible budgets, variety."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain import Constraints, Scored, SlotKey
from copilot.errors import BudgetInfeasible, NoCandidates
from copilot.services import assemble, rank
from copilot.tests.fakes import cand

HEADROOM = 8500


def scored(items: list[tuple[str, int, str]]) -> list[Scored]:
    c = Constraints(budget_paise=100_000)
    pool = [cand(i, paise=p, rid=r) for i, p, r in items]
    return rank.rank(pool, c, headroom_bp=HEADROOM)


pools = st.lists(
    st.tuples(
        st.text("abcdefgh", min_size=1, max_size=3),
        st.integers(min_value=100, max_value=60_000),
        st.sampled_from(["r1", "r2", "r3", "r4"]),
    ),
    min_size=1,
    max_size=25,
    unique_by=lambda t: (t[0], t[2]),
)


@settings(max_examples=300, deadline=None)
@given(
    lunch=pools,
    dinner=pools,
    budget=st.integers(min_value=10_000, max_value=2_000_000),
    lunch_days=st.sets(st.integers(0, 4), max_size=5),
    dinner_days=st.sets(st.integers(0, 6), max_size=7),
    headroom=st.integers(min_value=5000, max_value=10_000),
)
def test_total_never_exceeds_budget(
    lunch: list, dinner: list, budget: int, lunch_days: set, dinner_days: set, headroom: int
) -> None:
    c = Constraints(
        budget_paise=budget, lunch_days=tuple(sorted(lunch_days)), dinner_days=tuple(dinner_days)
    )
    ranked = {
        "lunch": rank.rank([cand(i, paise=p, rid=r) for i, p, r in lunch], c, headroom_bp=headroom),
        "dinner": rank.rank(
            [cand(i, paise=p, rid=r) for i, p, r in dinner], c, headroom_bp=headroom
        ),
    }
    slots = c.slots()
    cheapest = sum(min(s.candidate.price_paise for s in ranked[k.slot]) for k in slots)
    if cheapest > budget:
        with pytest.raises(BudgetInfeasible) as exc:
            assemble.assemble(slots, ranked, budget_paise=budget, headroom_bp=headroom)
        assert exc.value.min_budget_paise == cheapest
        return
    picks = assemble.assemble(slots, ranked, budget_paise=budget, headroom_bp=headroom)
    assert [p.key for p in picks] == slots
    assert sum(p.candidate.price_paise for p in picks) <= budget


def test_infeasible_reports_min_budget_and_slots() -> None:
    ranked = {"lunch": scored([("a", 15_000, "r1"), ("b", 20_000, "r2")])}
    slots = [SlotKey(d, "lunch") for d in range(5)]
    with pytest.raises(BudgetInfeasible) as exc:
        assemble.assemble(slots, ranked, budget_paise=20_000, headroom_bp=HEADROOM)
    assert exc.value.extra["min_budget_paise"] == 75_000
    assert exc.value.extra["slots"] == ["0:lunch", "1:lunch", "2:lunch", "3:lunch", "4:lunch"]


def test_no_candidates_for_a_slot() -> None:
    with pytest.raises(NoCandidates) as exc:
        assemble.assemble(
            [SlotKey(0, "lunch"), SlotKey(0, "dinner")],
            {"lunch": scored([("a", 10_000, "r1")]), "dinner": []},
            budget_paise=50_000,
            headroom_bp=HEADROOM,
        )
    assert exc.value.extra["slots"] == ["0:dinner"]
    assert assemble.assemble([], {}, budget_paise=10_000, headroom_bp=HEADROOM) == []


def test_variety_avoids_repeats_when_budget_allows() -> None:
    items = [(f"i{n}", 10_000 + n * 1000, f"r{n % 4}") for n in range(8)]
    picks = assemble.assemble(
        [SlotKey(d, "lunch") for d in range(5)],
        {"lunch": scored(items)},
        budget_paise=100_000,
        headroom_bp=HEADROOM,
    )
    ids = [p.candidate.menu_item_id for p in picks]
    assert len(set(ids)) == 5
    per_rest: dict[str, int] = {}
    for p in picks:
        per_rest[p.candidate.restaurant_id] = per_rest.get(p.candidate.restaurant_id, 0) + 1
    assert max(per_rest.values()) <= 2


def test_repeats_allowed_when_only_option_fits() -> None:
    picks = assemble.assemble(
        [SlotKey(d, "lunch") for d in range(3)],
        {"lunch": scored([("cheap", 10_000, "r1"), ("dear", 40_000, "r2")])},
        budget_paise=30_000,
        headroom_bp=HEADROOM,
    )
    assert [p.candidate.menu_item_id for p in picks] == ["cheap"] * 3


def test_rank_is_deterministic_and_prefers_target_price() -> None:
    c = Constraints(budget_paise=70_000, lunch_days=(0, 1, 2, 3, 4))
    target = rank.target_paise(70_000, 5, HEADROOM)
    assert target == 11_900
    pool = [cand("far", paise=30_000), cand("near", paise=12_000), cand("mid", paise=9_000)]
    first = [s.candidate.menu_item_id for s in rank.rank(pool, c, headroom_bp=HEADROOM)]
    again = [s.candidate.menu_item_id for s in rank.rank(reversed(pool), c, headroom_bp=HEADROOM)]
    assert first == again == ["near", "mid", "far"]


def test_rank_filters_diet_and_avoid_and_boosts_protein() -> None:
    pool = [
        cand("a", 100, name="Chicken Roll", veg=False),
        cand("b", 100, name="Paneer Roll"),
        cand("c", 100, name="Veg Noodles"),
        cand("d", 100, name="Onion Pakora"),
    ]
    veg = Constraints(budget_paise=50_000, diet=("veg", "high_protein"), cuisines_avoid=("noodle",))
    ranked = rank.rank(pool, veg, headroom_bp=HEADROOM)
    assert [s.candidate.menu_item_id for s in ranked] == ["b", "d"]
    jain = Constraints(budget_paise=50_000, diet=("jain",))
    assert [s.candidate.menu_item_id for s in rank.rank(pool, jain, headroom_bp=HEADROOM)] == [
        "b",
        "c",
    ]


def test_best_replacement() -> None:
    options = scored([("a", 10_000, "r1"), ("b", 20_000, "r2"), ("c", 5_000, "r3")])
    best = assemble.best_replacement(options, exclude={("r1", "a")}, max_price_paise=15_000)
    assert best is not None and best.candidate.menu_item_id == "c"
    assert (
        assemble.best_replacement(options, exclude=set(), max_price_paise=1, accept=lambda s: True)
        is None
    )
    assert (
        assemble.best_replacement(
            options, exclude=set(), max_price_paise=99_999, accept=lambda s: False
        )
        is None
    )
