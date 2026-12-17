"""Test doubles: an in-memory FoodSource and a scripted LLM provider (no network, no real LLM)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from copilot.domain import Candidate
from copilot.llm.base import LLMBadOutput, LLMRateLimited, LLMResult, LLMUnavailable, Msg
from copilot.services.sources import MenuEntry, MenuPage, RestaurantHit, SourceStats

CAMPUS = "addr-campus"
PG = "addr-pg"
T0 = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)


@dataclass
class FakeRestaurant:
    id: str
    name: str
    distance_km: float
    items: list[MenuEntry]
    is_open: bool = True
    rating: float = 4.2
    cuisines: tuple[str, ...] = ("north indian",)

    def hit(self) -> RestaurantHit:
        return RestaurantHit(
            self.id, self.name, self.is_open, self.distance_km, self.rating, self.cuisines
        )


def item(
    iid: str, name: str, rupees: int, veg: bool | None = True, category: str = "Mains"
) -> MenuEntry:
    return MenuEntry(id=iid, name=name, price_paise=rupees * 100, is_veg=veg, category=category)


def catalog() -> list[FakeRestaurant]:
    return [
        FakeRestaurant(
            "r-thali",
            "Fixture Thali House",
            0.6,
            [
                item("i-mini-thali", "Mini Veg Thali", 120),
                item("i-jain-thali", "Jain Thali", 150),
                item("i-dal-rice", "Dal Rice Bowl", 110),
                item("i-chaas", "Masala Chaas", 40, category="Drinks"),
            ],
            cuisines=("thali", "gujarati"),
        ),
        FakeRestaurant(
            "r-biryani",
            "Fixture Biryani Point",
            1.4,
            [
                item("i-veg-biryani", "Veg Biryani", 180),
                item("i-chk-biryani", "Chicken Biryani", 240, veg=False),
                item("i-egg-biryani", "Egg Biryani", 200, veg=False),
                item("i-gulab", "Gulab Jamun", 60, category="Desserts"),
            ],
            cuisines=("biryani",),
        ),
        FakeRestaurant(
            "r-south",
            "Fixture Dosa Corner",
            0.9,
            [
                item("i-masala-dosa", "Masala Dosa", 90),
                item("i-plain-dosa", "Plain Dosa", 70),
                item("i-paneer-dosa", "Paneer Dosa", 130),
            ],
            cuisines=("south indian", "dosa"),
        ),
        FakeRestaurant(
            "r-wrap",
            "Fixture Wrap Co",
            2.2,
            [
                item("i-paneer-wrap", "Paneer Wrap", 140),
                item("i-chk-wrap", "Chicken Wrap", 160, veg=False),
                item("i-aloo-wrap", "Aloo Tikki Wrap", 100),
            ],
            cuisines=("wraps", "fast food"),
        ),
        FakeRestaurant("r-closed", "Closed Kitchen", 0.3, [item("i-x", "Rajma Rice", 50)], False),
        FakeRestaurant("r-far", "Far Away Diner", 6.5, [item("i-far", "Rajma Chawal", 80)]),
    ]


class FakeSource:
    def __init__(self, restaurants: list[FakeRestaurant] | None = None) -> None:
        self.restaurants = restaurants if restaurants is not None else catalog()
        self.stats = SourceStats()
        self.addresses = {CAMPUS, PG}
        self.scope = "conn-1"

    async def cache_scope(self) -> str:
        return self.scope

    async def address_ids(self) -> set[str]:
        self.stats.address_pages += 1
        return set(self.addresses)

    async def search_restaurants(self, query: str, address_id: str) -> list[RestaurantHit]:
        self.stats.searches += 1
        return [r.hit() for r in self.restaurants]

    async def restaurant_menu(self, restaurant_id: str, address_id: str, page: int) -> MenuPage:
        self.stats.menu_pages += 1
        rest = next(r for r in self.restaurants if r.id == restaurant_id)
        return MenuPage(rest.hit(), tuple(rest.items) if page == 1 else (), has_more=False)

    async def search_dishes(self, query: str, address_id: str, veg_only: bool) -> MenuPage:
        self.stats.dish_searches += 1
        return MenuPage(None, (), has_more=False)


def cand(
    iid: str,
    rupees: int | None = None,
    *,
    paise: int | None = None,
    rid: str = "r1",
    name: str | None = None,
    veg: bool | None = True,
) -> Candidate:
    return Candidate(
        restaurant_id=rid,
        restaurant_name=f"Rest {rid}",
        menu_item_id=iid,
        name=name or f"Item {iid}",
        price_paise=paise if paise is not None else (rupees or 100) * 100,
        is_veg=veg,
        category="Mains",
        source_tool="get_restaurant_menu",
        fetched_at=T0,
        rating=4.0,
        distance_km=1.0,
    )


Step = dict[str, Any] | str | Exception


@dataclass
class ScriptedProvider:
    """Replays a script of replies. A dict is returned as JSON text; a str as raw text."""

    name: str
    script: list[Step] = field(default_factory=list)
    calls: list[list[Msg]] = field(default_factory=list)

    async def complete(
        self,
        messages: list[Msg],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResult:
        self.calls.append(list(messages))
        step = self.script.pop(0) if self.script else LLMUnavailable("exhausted")
        if isinstance(step, Exception):
            raise step
        text = json.dumps(step) if isinstance(step, dict) else step
        parsed: Any = step if isinstance(step, dict) else None
        if not text:
            raise LLMBadOutput("empty_text")
        return LLMResult(text, parsed, self.name, 5, 10, 5)


def down(name: str = "gemini") -> ScriptedProvider:
    return ScriptedProvider(name, [LLMRateLimited("http_429")] * 10)
