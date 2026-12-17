"""10-minute menu cache (ADR 0015 key shape), scoped by Swiggy connection. Only the minimal
parsed menu is stored (ids, names, plan prices, veg flag, category, restaurant id/name).

Keys:
- `copilot:menu:{scope}:{restaurant_id}:{address_id}:{page}` for get_restaurant_menu pages;
- `copilot:dish:{scope}:{address_id}:{veg}:{query}` for cross-restaurant search_menu results.

INTEGRATION POINT (M1 lane): the contract asks Copilot to share `drop/services/menu_cache.py`.
That module does not exist yet; when it lands, route `get_page` through it. The prefixes here are
distinct, so the two caches can never read each other's values.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import TYPE_CHECKING

from django.core.cache import cache
from django.utils import timezone

from copilot.services.sources import MenuPage

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from copilot.services.sources import FoodSource


def key(scope: str, restaurant_id: str, address_id: str, page: int) -> str:
    return f"copilot:menu:{scope}:{restaurant_id}:{address_id}:{page}"


def dish_key(scope: str, address_id: str, veg_only: bool, query: str) -> str:
    digest = hashlib.sha256(query.encode()).hexdigest()[:16]
    return f"copilot:dish:{scope}:{address_id}:{int(veg_only)}:{digest}"


async def _cached(
    k: str, fetch: Callable[[], Awaitable[MenuPage]], ttl_seconds: int
) -> tuple[MenuPage, datetime]:
    raw = await cache.aget(k)
    if isinstance(raw, dict):
        try:
            return MenuPage.from_cache(raw["page"]), datetime.fromisoformat(raw["fetched_at"])
        except (KeyError, TypeError, ValueError, IndexError):
            await cache.adelete(k)
    result = await fetch()
    fetched_at = timezone.now()
    await cache.aset(
        k, {"page": result.to_cache(), "fetched_at": fetched_at.isoformat()}, ttl_seconds
    )
    return result, fetched_at


async def get_page(
    source: FoodSource,
    *,
    scope: str,
    restaurant_id: str,
    address_id: str,
    page: int,
    ttl_seconds: int,
) -> tuple[MenuPage, datetime]:
    """(menu page, when the tool returned it). A cache hit makes no tool call."""
    return await _cached(
        key(scope, restaurant_id, address_id, page),
        lambda: source.restaurant_menu(restaurant_id, address_id, page),
        ttl_seconds,
    )


async def get_dishes(
    source: FoodSource,
    *,
    scope: str,
    query: str,
    address_id: str,
    veg_only: bool,
    ttl_seconds: int,
) -> tuple[MenuPage, datetime]:
    return await _cached(
        dish_key(scope, address_id, veg_only, query),
        lambda: source.search_dishes(query, address_id, veg_only),
        ttl_seconds,
    )
