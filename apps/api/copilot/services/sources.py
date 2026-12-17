"""Where the Copilot reads Swiggy Food data. The graph depends on the `FoodSource` protocol only.

`McpFoodSource` calls through our backend wrappers (`swiggy/tools/food.py` ToolRefs) with the
user's own token, so schema validation, retries, audit and error mapping stay in the swiggy app.
Menu payloads are parsed with copilot's tolerant planner rules (`menu_parse`, live samples). The
Copilot reads only `get_addresses`, `search_restaurants`, `search_menu` and
`get_restaurant_menu`; it never touches cart, coupon, payment or placement tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from copilot.services import menu_parse
from swiggy.client import SwiggyMcp
from swiggy.tools import food, unwrap


@dataclass(frozen=True)
class RestaurantHit:
    id: str
    name: str
    is_open: bool
    distance_km: float | None
    rating: float | None
    cuisines: tuple[str, ...] = ()


@dataclass(frozen=True)
class MenuEntry:
    """A plannable item: price is base + default variations, in paise."""

    id: str
    name: str
    price_paise: int
    is_veg: bool | None
    category: str
    restaurant_id: str = ""
    restaurant_name: str = ""
    distance_km: float | None = None

    def to_row(self) -> list[Any]:
        return [
            self.id,
            self.name,
            self.price_paise,
            self.is_veg,
            self.category,
            self.restaurant_id,
            self.restaurant_name,
            self.distance_km,
        ]

    @classmethod
    def from_row(cls, row: list[Any]) -> MenuEntry:
        return cls(
            str(row[0]),
            str(row[1]),
            int(row[2]),
            row[3],
            str(row[4]),
            str(row[5]),
            str(row[6]),
            row[7],
        )


@dataclass(frozen=True)
class MenuPage:
    restaurant: RestaurantHit | None
    items: tuple[MenuEntry, ...]
    has_more: bool

    def to_cache(self) -> dict[str, Any]:
        r = self.restaurant
        return {
            "restaurant": None
            if r is None
            else {
                "id": r.id,
                "name": r.name,
                "is_open": r.is_open,
                "distance_km": r.distance_km,
                "rating": r.rating,
                "cuisines": list(r.cuisines),
            },
            "items": [i.to_row() for i in self.items],
            "has_more": self.has_more,
        }

    @classmethod
    def from_cache(cls, raw: dict[str, Any]) -> MenuPage:
        r = raw.get("restaurant")
        restaurant = (
            None
            if not isinstance(r, dict)
            else RestaurantHit(
                id=str(r["id"]),
                name=str(r["name"]),
                is_open=bool(r["is_open"]),
                distance_km=r.get("distance_km"),
                rating=r.get("rating"),
                cuisines=tuple(r.get("cuisines") or ()),
            )
        )
        items = tuple(MenuEntry.from_row(i) for i in raw.get("items", []))
        return cls(restaurant=restaurant, items=items, has_more=bool(raw.get("has_more")))


ToolName = Literal["get_restaurant_menu", "search_menu"]


@dataclass
class SourceStats:
    searches: int = 0
    menu_pages: int = 0
    dish_searches: int = 0
    address_pages: int = 0


class FoodSource(Protocol):
    stats: SourceStats

    async def cache_scope(self) -> str:
        """A key that scopes cached menus to this Swiggy connection (never the user id)."""
        ...

    async def address_ids(self) -> set[str]: ...

    async def search_restaurants(self, query: str, address_id: str) -> list[RestaurantHit]: ...

    async def restaurant_menu(self, restaurant_id: str, address_id: str, page: int) -> MenuPage: ...

    async def search_dishes(self, query: str, address_id: str, veg_only: bool) -> MenuPage:
        """Cross-restaurant `search_menu` results (each entry carries its restaurant)."""
        ...


def _hit(r: food.Restaurant) -> RestaurantHit:
    return RestaurantHit(
        id=r.id,
        name=r.name,
        is_open=r.is_open,
        distance_km=r.distance_km,
        rating=r.rating,
        cuisines=tuple(r.cuisines),
    )


def entries(pairs: list[tuple[str, dict[str, Any]]]) -> tuple[MenuEntry, ...]:
    out: list[MenuEntry] = []
    for category, raw in pairs:
        item_id = menu_parse.item_id(raw)
        name = raw.get("name")
        price = menu_parse.plan_price_paise(raw)
        if item_id is None or not isinstance(name, str) or price is None:
            continue
        out.append(
            MenuEntry(
                id=item_id,
                name=name,
                price_paise=price,
                is_veg=menu_parse.is_veg(raw),
                category=category or str(raw.get("category") or ""),
                restaurant_id=str(raw.get("restaurant_id") or raw.get("restaurantId") or ""),
                restaurant_name=str(raw.get("restaurant_name") or raw.get("restaurantName") or ""),
                distance_km=menu_parse.as_float(raw.get("distanceKm")),
            )
        )
    return tuple(out)


MENU_PAGE_SIZE = 8
ADDRESS_PAGES = 3


class McpFoodSource:
    def __init__(self, user_id: Any, *, mcp: SwiggyMcp | None = None) -> None:
        self.mcp = mcp or SwiggyMcp(user_id)
        self.stats = SourceStats()

    async def cache_scope(self) -> str:
        grant = await self.mcp.grant()
        return str(grant.connection_id)

    async def address_ids(self) -> set[str]:
        ids: set[str] = set()
        for page in range(1, ADDRESS_PAGES + 1):
            self.stats.address_pages += 1
            result = await food.get_addresses(self.mcp, page=page, page_size=10)
            ids.update(a.id for a in result.addresses)
            if not result.pagination.has_more:
                break
        return ids

    async def search_restaurants(self, query: str, address_id: str) -> list[RestaurantHit]:
        self.stats.searches += 1
        result = await food.search_restaurants(self.mcp, query=query, address_id=address_id)
        return [_hit(r) for r in result.restaurants]

    async def restaurant_menu(self, restaurant_id: str, address_id: str, page: int) -> MenuPage:
        self.stats.menu_pages += 1
        payload = await food.GET_RESTAURANT_MENU.call(
            self.mcp,
            {
                "restaurantId": restaurant_id,
                "addressId": address_id,
                "page": page,
                "pageSize": MENU_PAGE_SIZE,
            },
        )
        data = unwrap(payload)
        restaurant: RestaurantHit | None = None
        raw_rest = data.get("restaurant")
        if isinstance(raw_rest, dict):
            try:
                restaurant = _hit(food.Restaurant.model_validate(raw_rest))
            except ValueError:
                restaurant = None
        has_more = data.get("hasMore", data.get("has_more"))
        return MenuPage(
            restaurant=restaurant,
            items=entries(menu_parse.menu_items(data)),
            has_more=has_more is True,
        )

    async def search_dishes(self, query: str, address_id: str, veg_only: bool) -> MenuPage:
        self.stats.dish_searches += 1
        payload = await food.SEARCH_MENU.call(
            self.mcp,
            {"query": query, "addressId": address_id, "vegFilter": 1 if veg_only else None},
        )
        data = unwrap(payload)
        raw_items = [("", i) for i in data.get("items") or [] if isinstance(i, dict)]
        return MenuPage(restaurant=None, items=entries(raw_items), has_more=False)
