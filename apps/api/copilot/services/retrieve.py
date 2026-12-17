"""The retrieve node (ADR 0019). Code only; the LLM never sees these calls or their IDs.

Per address: `search_restaurants` for ≤ 4 queries (cuisines_like first, then the seed queries),
keep OPEN restaurants (lunch: within the campus radius). Then, in parallel under a semaphore of 4
and a wall-clock budget, through the 10-min cache:
- `get_restaurant_menu` pages 1..`COPILOT_MENU_PAGES` for the nearest `COPILOT_MAX_RESTAURANTS`;
- cross-restaurant `search_menu` for the same queries (vegFilter for veg/Jain), keeping dishes
  only from restaurants confirmed OPEN above.
Keep plannable items (menu_parse rules: in stock, default variations priced in) at or above
`COPILOT_MIN_ITEM_PAISE` outside snack/drink categories. Every candidate is recorded in the
provenance ledger with its tool and fetch time.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import structlog

from copilot.domain import Candidate, Ledger, SourceTool, record
from copilot.services import menu_cache
from swiggy.errors import SwiggyTimeout

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from copilot.conf import PlannerConfig
    from copilot.services.sources import FoodSource, MenuEntry, RestaurantHit

logger = structlog.get_logger("copilot.retrieve")
MAX_QUERIES = 4
CONCURRENCY = 4


@dataclass
class Retrieved:
    pool: list[Candidate] = field(default_factory=list)
    ledger: Ledger = field(default_factory=dict)


def queries_for(cuisines_like: Sequence[str], seeds: Sequence[str]) -> list[str]:
    out: list[str] = []
    for raw in [*cuisines_like, *seeds]:
        q = raw.strip().lower()
        if q and q not in out:
            out.append(q)
        if len(out) == MAX_QUERIES:
            break
    return out


def _excluded_category(category: str, excluded: Sequence[str]) -> bool:
    lowered = category.lower()
    return any(word in lowered for word in excluded)


async def _restaurants(
    source: FoodSource, address_id: str, queries: Sequence[str], *, campus: bool, cfg: PlannerConfig
) -> list[RestaurantHit]:
    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(q: str) -> list[RestaurantHit]:
        async with sem:
            return await source.search_restaurants(q, address_id)

    results = await asyncio.gather(*(one(q) for q in queries))
    chosen: dict[str, RestaurantHit] = {}
    for hits in results:
        for hit in hits:
            if hit.id in chosen or not hit.is_open:
                continue
            if campus and (hit.distance_km is None or hit.distance_km * 1000 > cfg.radius_m):
                continue
            chosen[hit.id] = hit
    return sorted(
        chosen.values(),
        key=lambda h: (h.distance_km if h.distance_km is not None else 1e9, h.name, h.id),
    )


async def retrieve(
    source: FoodSource,
    *,
    address_id: str,
    cuisines_like: Sequence[str],
    campus: bool,
    cfg: PlannerConfig,
    veg_only: bool = False,
    retrieved: Retrieved | None = None,
) -> Retrieved:
    out = retrieved if retrieved is not None else Retrieved()
    scope = await source.cache_scope()
    queries = queries_for(cuisines_like, cfg.seed_queries)
    eligible = await _restaurants(source, address_id, queries, campus=campus, cfg=cfg)
    by_id = {h.id: h for h in eligible}
    restaurants = eligible[: cfg.max_restaurants]
    sem = asyncio.Semaphore(CONCURRENCY)
    found: list[Candidate] = []

    def keep(item: MenuEntry) -> bool:
        return item.price_paise >= cfg.min_item_paise and not _excluded_category(
            item.category, cfg.exclude_categories
        )

    def candidate(item: MenuEntry, hit: RestaurantHit, tool: SourceTool, at: datetime) -> Candidate:
        return Candidate(
            restaurant_id=hit.id,
            restaurant_name=hit.name,
            menu_item_id=item.id,
            name=item.name,
            price_paise=item.price_paise,
            is_veg=item.is_veg,
            category=item.category,
            source_tool=tool,
            fetched_at=at,
            rating=hit.rating,
            distance_km=hit.distance_km,
            cuisines=hit.cuisines,
        )

    async def dishes(query: str) -> None:
        async with sem:
            page, fetched_at = await menu_cache.get_dishes(
                source,
                scope=scope,
                query=query,
                address_id=address_id,
                veg_only=veg_only,
                ttl_seconds=cfg.menu_cache_seconds,
            )
        for item in page.items:
            hit = by_id.get(item.restaurant_id)  # only restaurants confirmed OPEN (and in radius)
            if hit is not None and keep(item):
                found.append(candidate(item, hit, "search_menu", fetched_at))

    async def read(hit: RestaurantHit) -> None:
        for page_no in range(1, cfg.menu_pages + 1):
            async with sem:
                page, fetched_at = await menu_cache.get_page(
                    source,
                    scope=scope,
                    restaurant_id=hit.id,
                    address_id=address_id,
                    page=page_no,
                    ttl_seconds=cfg.menu_cache_seconds,
                )
            if page.restaurant is not None and not page.restaurant.is_open:
                return
            found.extend(
                candidate(item, hit, "get_restaurant_menu", fetched_at)
                for item in page.items
                if keep(item)
            )
            if not page.has_more:
                return

    try:
        async with asyncio.timeout(cfg.retrieve_budget_seconds):
            await asyncio.gather(*(read(h) for h in restaurants), *(dishes(q) for q in queries))
    except TimeoutError:
        logger.warning("copilot.retrieve_budget_exceeded", collected=len(found))
        if not found:
            raise SwiggyTimeout() from None
    # Menu pages first, so an item seen by both tools keeps its get_restaurant_menu price.
    found.sort(key=lambda c: c.source_tool != "get_restaurant_menu")
    seen = {c.key for c in out.pool}
    for cand in found:
        if cand.key in seen:
            continue
        seen.add(cand.key)
        out.pool.append(cand)
        record(out.ledger, cand)
    return out
