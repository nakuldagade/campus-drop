"""Diet heuristics, explanation post-check, validate, money, minimisation, constraints, parsing."""

from __future__ import annotations

from dataclasses import replace

import pytest

from copilot.domain import Constraints, LedgerEntry, Pick, SlotKey
from copilot.errors import ValidateFailed
from copilot.llm.outputs import IntentChanges, ParsedConstraints
from copilot.services import constraints as cs
from copilot.services import diet, explain_check, menu_parse, template, validate
from copilot.services.minimise import scrub
from copilot.services.money import format_inr
from copilot.services.sources import MenuEntry, MenuPage, RestaurantHit, entries
from copilot.tests.fakes import T0, cand


# ---------------------------------------------------------------------------------- diet
@pytest.mark.parametrize(
    ("name", "veg", "labels"),
    [
        ("Jain Thali", True, ("veg", "likely_jain")),
        ("Aloo Paratha", True, ("veg",)),
        ("Paneer Tikka", True, ("veg", "likely_jain", "protein_rich")),
        ("Onion Uttapam", True, ("veg",)),
        ("Chicken Biryani", False, ("protein_rich",)),
        ("Dal Khichdi", True, ("veg", "likely_jain", "protein_rich")),
        ("Mystery Box", None, ()),
    ],
)
def test_labels(name: str, veg: bool | None, labels: tuple[str, ...]) -> None:
    assert diet.labels(name, veg) == labels


def test_diet_filters() -> None:
    egg = cand("e", name="Egg Curry", veg=False)
    chicken_egg = cand("c", name="Chicken Egg Roll", veg=False)
    unknown = cand("u", name="Thali", veg=None)
    assert diet.allowed(egg, ["eggetarian"]) and not diet.allowed(chicken_egg, ["eggetarian"])
    assert not diet.allowed(unknown, ["veg"]) and diet.allowed(unknown, ["non_veg"])
    assert not diet.allowed(cand("g", name="Garlic Naan"), ["jain"])
    assert diet.allowed(cand("v", name="Veg Thali"), ["eggetarian"])
    assert diet.wants_protein(["veg", "high_protein"])


def test_jain_keywords_are_configurable(settings) -> None:
    settings.COPILOT_JAIN_EXCLUDE = "biryani"
    assert diet.labels("Veg Biryani", True) == ("veg",)
    assert diet.labels("Onion Rings", True) == ("veg", "likely_jain")


def test_copy_never_states_nutrition() -> None:
    for text in (*diet.LABEL_COPY.values(), diet.DIET_NOTE, diet.PRICE_NOTE):
        assert explain_check._NUTRITION.search(text.replace("calories", "")) is None
    assert diet.LABEL_COPY["likely_jain"] == "Likely Jain-friendly · confirm with restaurant"
    assert diet.LABEL_COPY["protein_rich"] == "Protein-rich (estimate)"


# ---------------------------------------------------------------------------------- post-check
ALLOWED = {12_000, 15_000, 100_000, 27_000, 73_000}


@pytest.mark.parametrize(
    ("text", "ok", "reason"),
    [
        ("Mini Thali at ₹120 and Jain Thali at Rs. 150 keep you at ₹270.", True, ""),
        ("Your budget of ₹1,000 leaves 730 rupees.", True, ""),
        ("5 lunches, 2 dinners.", True, ""),
        ("A thali for ₹99 is a steal.", False, "unknown_amount"),
        ("Only 99/- each!", False, "unknown_amount"),
        ("About 450 calories per meal.", False, "nutrition_claim"),
        ("Paneer has 20g protein.", False, "nutrition_claim"),
        ("Protein: 18 per bowl.", False, "nutrition_claim"),
        ("Order at https://evil.test now", False, "link_or_markup"),
        ("Pick 42 dishes.", False, "unknown_number"),
        ("   ", False, "empty"),
        ("x" * 601, False, "too_long"),
    ],
)
def test_explain_check(text: str, ok: bool, reason: str) -> None:
    result = explain_check.check(text, ALLOWED)
    assert (result.ok, result.reason) == (ok, reason)


def test_counts_are_allowed_bare_only() -> None:
    assert explain_check.check("Here are 12 meals.", set(), counts=[12]).ok
    assert not explain_check.check("₹12 each", set(), counts=[12]).ok


def test_template_passes_its_own_check() -> None:
    picks = [
        Pick(SlotKey(d, "lunch"), cand(f"i{d}", 120, name="Jain Thali"), ("veg", "likely_jain"))
        for d in range(5)
    ]
    text = template.explanation(picks, budget_paise=100_000, total_paise=60_000)
    assert "₹1,000" in text and "₹600" in text and "₹400" in text and "confirm" in text
    allowed = template.allowed_amounts(picks, budget_paise=100_000, total_paise=60_000)
    assert explain_check.check(text, allowed, counts=[5]).ok
    single = template.explanation(picks[:1], budget_paise=10_000, total_paise=1_000)
    assert "1 meal " in single


# ---------------------------------------------------------------------------------- validate
def _plan() -> tuple[list[Pick], dict, Constraints]:
    c = Constraints(budget_paise=30_000, lunch_days=(0, 1))
    picks = [
        Pick(SlotKey(0, "lunch"), cand("a", 100, name="Veg Thali"), ("veg", "likely_jain")),
        Pick(SlotKey(1, "lunch"), cand("b", 120, name="Veg Pulao"), ("veg", "likely_jain")),
    ]
    ledger = {
        p.candidate.key: LedgerEntry(p.candidate.price_paise, "search_menu", T0) for p in picks
    }
    return picks, {"lunch": ledger}, c


def test_validate_accepts_sourced_plan() -> None:
    picks, ledgers, c = _plan()
    validate.validate(picks, ledgers, c)
    assert validate.problems(picks, ledgers, c) == []


@pytest.mark.parametrize(
    "mutate",
    ["unsourced", "price", "budget", "labels", "diet", "slots", "dup"],
)
def test_validate_rejects(mutate: str) -> None:
    picks, ledgers, c = _plan()
    if mutate == "unsourced":
        picks[0] = replace(picks[0], candidate=replace(picks[0].candidate, menu_item_id="zz"))
    elif mutate == "price":
        picks[0] = replace(picks[0], candidate=replace(picks[0].candidate, price_paise=9_900))
    elif mutate == "budget":
        c = replace(c, budget_paise=15_000)
    elif mutate == "labels":
        picks[0] = replace(picks[0], labels=("veg",))
    elif mutate == "diet":
        c = replace(c, diet=("jain",))
        picks[0] = replace(
            picks[0], candidate=replace(picks[0].candidate, name="Onion Thali"), labels=("veg",)
        )
    elif mutate == "slots":
        c = replace(c, lunch_days=(0, 1, 2))
    else:
        picks.append(picks[0])
    with pytest.raises(ValidateFailed):
        validate.validate(picks, ledgers, c)


# ---------------------------------------------------------------------------------- small helpers
def test_format_inr() -> None:
    assert format_inr(12_345) == "₹123.45"
    assert format_inr(120_000) == "₹1,200"
    assert format_inr(10_000_000) == "₹1,00,000"
    assert format_inr(-5_000) == "-₹50"
    assert format_inr(99) == "₹0.99"


def test_scrub() -> None:
    text = "mail me at a.b@svkmmumbai.onmicrosoft.com or @rahul_k, call +91 98765 43210"
    out = scrub(text)
    assert "svkm" not in out and "rahul" not in out and "98765" not in out
    assert out.count("[removed]") == 3
    assert scrub("budget 1500 for 5 days") == "budget 1500 for 5 days"
    assert len(scrub("x" * 900)) == 600


def test_merge_parsed_form_wins_and_notes_narrow() -> None:
    form = Constraints(
        budget_paise=100_000,
        diet=("veg",),
        cuisines_like=("thali",),
        lunch_address_id="a",
        explicit=frozenset({"lunch_days"}),
    )
    parsed = ParsedConstraints(
        diet=["jain", "non_veg", "high_protein"],
        lunch_days=[0, 1],
        dinner_days=[5],
        cuisines_like=["South Indian", "x"],
        cuisines_avoid=["thali", "chinese"],
    )
    merged = cs.merge_parsed(form, parsed)
    assert merged.diet == ("jain", "high_protein")
    assert merged.lunch_days == form.lunch_days  # explicit form value wins
    assert merged.dinner_days == ()  # no dinner address: ignored
    assert merged.cuisines_like == ("thali", "south indian")
    assert merged.cuisines_avoid == ("chinese",)
    loose = cs.merge_parsed(replace(form, explicit=frozenset()), parsed)
    assert loose.lunch_days == (0, 1)
    assert cs.merge_diet(["jain"], ["veg"]) == ("jain",)
    assert cs.merge_diet([], []) == ()
    assert cs.clean_diet(["veg", "jain", "bogus", "veg"]) == ("veg",)


def test_apply_changes() -> None:
    c = Constraints(budget_paise=100_000, lunch_address_id="a", dinner_address_id="")
    out = cs.apply_changes(
        c,
        IntentChanges(
            diet=["veg"],
            lunch_days=[0, 9],
            dinner_days=[1],
            cuisines_like=["Biryani"],
            cuisines_avoid=["Chinese"],
        ),
    )
    assert out.diet == ("veg",) and out.lunch_days == (0,) and out.dinner_days == ()
    assert out.cuisines_like == ("biryani",) and out.cuisines_avoid == ("chinese",)
    assert c.to_json()["lunch_days"] == [0, 1, 2, 3, 4]


# ---------------------------------------------------------------------------------- live parsing
def test_plan_price_uses_default_variations_and_stock_rules() -> None:
    base = {"menu_item_id": "1", "name": "Thali", "price": 299, "isVeg": True, "inStock": 1}
    assert menu_parse.plan_price_paise(base) == 29_900
    flat = {
        **base,
        "variations": [
            {"id": "v1", "groupId": "g1", "name": "Regular", "default": 1, "inStock": 1},
            {"id": "v2", "groupId": "g1", "name": "Large", "price": 60, "inStock": 1},
            {"id": "v3", "groupId": "g2", "price": 25.5, "default": 1, "inStock": 1},
        ],
    }
    assert menu_parse.plan_price_paise(flat) == 29_900 + 2_550
    grouped = {
        **base,
        "variantsV2": [
            {"group_id": "g", "variations": [{"id": "a", "price": 10, "default": 1, "inStock": 1}]}
        ],
    }
    assert menu_parse.plan_price_paise(grouped) is None  # the rooms service cannot order it
    no_default = {**base, "variations": [{"id": "v", "groupId": "g", "inStock": 1}]}
    oos_default = {**base, "variations": [{"id": "v", "groupId": "g", "default": 1}]}
    needs_addon = {**base, "addons": [{"groupId": "x", "minAddons": 1, "choices": []}]}
    absent_stock = {k: v for k, v in base.items() if k != "inStock"}
    bad_price = {**base, "price": "abc"}
    sub_paise = {**base, "price": 1.005}
    weird = {**base, "variations": ["x"]}
    for raw in (no_default, oos_default, needs_addon, absent_stock, bad_price, sub_paise, weird):
        assert menu_parse.plan_price_paise(raw) is None
    assert menu_parse.plan_price_paise({**base, "price": 0}) is None


def test_menu_parsing_helpers() -> None:
    data = {
        "categories": [
            {
                "name": "Thalis",
                "items": [{"id": "1", "name": "A", "price": 100, "inStock": 1, "isVeg": 1}],
                "subcategories": [
                    {
                        "name": "Mini",
                        "items": [{"id": 2, "name": "B", "price": "₹80", "inStock": True}],
                    }
                ],
            },
            "junk",
        ]
    }
    got = entries(menu_parse.menu_items(data))
    assert [(e.id, e.category, e.price_paise, e.is_veg) for e in got] == [
        ("1", "Thalis", 10_000, True),
        ("2", "Thalis · Mini", 8_000, None),
    ]
    dish = entries(
        [
            (
                "",
                {
                    "menu_item_id": "9",
                    "name": "Dosa",
                    "price": 90,
                    "inStock": 1,
                    "restaurant_id": "r9",
                    "restaurant_name": "R",
                    "distanceKm": "1.5",
                },
            ),
            ("", {"name": "no id", "price": 10, "inStock": 1}),
        ]
    )
    assert [(d.restaurant_id, d.distance_km) for d in dish] == [("r9", 1.5)]
    assert menu_parse.as_float(True) is None and menu_parse.as_float("x") is None
    assert menu_parse.is_veg({"isVeg": 0}) is False


def test_menu_page_cache_roundtrip() -> None:
    page = MenuPage(
        RestaurantHit("r", "R", True, 1.0, 4.0, ("thali",)),
        (MenuEntry("i", "Thali", 100, True, "Mains", "r", "R", 1.0),),
        has_more=True,
    )
    assert MenuPage.from_cache(page.to_cache()) == page
    empty = MenuPage(None, (), has_more=False)
    assert MenuPage.from_cache(empty.to_cache()) == empty
