"""Menu normalisation and the 10 minute host-token menu cache (ADR 0015, contract deviations 1-2).

Prices never come from the client: lines are priced from this cache, which is filled from
`get_restaurant_menu` / `search_menu` calls made with the HOST's Swiggy token.

Orderable (live samples, 2026-12-16): the item is confirmed in stock, every variation group has a
`default: 1` in-stock choice (those defaults are sent as `variants` and their additive prices are
added to the base price), and no addon group is mandatory (`minAddons > 0`).
"""

from __future__ import annotations

from typing import Any

from asgiref.sync import sync_to_async
from django.core.cache import cache

from core.hashing import hash_user_id
from drop.errors import MenuItemUnavailable
from drop.gateway import FoodGateway
from swiggy.tools import food
from swiggy.tools.money import to_paise

TTL_SECONDS = 600
MAX_PAGES = 15
Item = dict[str, Any]


def _truthy(value: Any) -> bool:
    return value is True or value == 1


def _extra(model: Any, key: str) -> Any:
    return (getattr(model, "model_extra", None) or {}).get(key)


def _choices(item: food.MenuItem) -> dict[str, list[tuple[str, int, bool, bool]]]:
    """group_id -> [(variation_id, additive price paise, is_default, in_stock)]."""
    groups: dict[str, list[tuple[str, int, bool, bool]]] = {}
    for entry in (*item.variations, *item.variants_v2):
        if entry.variations:  # nested: a group holding variations
            for v in entry.variations:
                groups.setdefault(entry.group_id, []).append(
                    (
                        v.variation_id,
                        v.price_paise or 0,
                        _truthy(_extra(v, "default")),
                        _truthy(_extra(v, "inStock")),
                    )
                )
        else:  # flat (live legacy format): the entry is one variation carrying its groupId
            raw_id = _extra(entry, "id")
            if raw_id is None:
                continue
            raw_price = _extra(entry, "price")
            price = to_paise(raw_price) if raw_price not in (None, "") else 0
            groups.setdefault(entry.group_id, []).append(
                (str(raw_id), price, _truthy(_extra(entry, "default")), _truthy(_extra(entry, "inStock")))
            )
    return groups


def normalise_item(item: food.MenuItem) -> Item:
    groups = _choices(item)
    variants: list[dict[str, str]] = []
    extra_price = 0
    variants_ok = True
    for group_id, choices in groups.items():
        picked = next((c for c in choices if c[2] and c[3]), None)
        if picked is None:
            variants_ok = False
            continue
        variants.append({"group_id": group_id, "variation_id": picked[0]})
        extra_price += picked[1]
    mandatory_addons = any(
        int(_extra(a, "minAddons") or 0) > 0 for a in item.addons
    )
    in_stock = item.in_stock is True
    description = _extra(item, "description")
    return {
        "id": item.id,
        "name": item.name,
        "description": description if isinstance(description, str) else None,
        "price_paise": item.price_paise + (extra_price if variants_ok else 0),
        "is_veg": item.is_veg,
        "in_stock": in_stock,
        "customisable": bool(groups or item.addons or _extra(item, "hasVariants") or _extra(item, "hasAddons")),
        "orderable": in_stock and variants_ok and not mandatory_addons,
        "variants": variants if variants_ok else [],
    }


def normalise_menu(menu: food.Menu, restaurant_id: str) -> dict[str, Any]:
    cats: dict[str, list[Item]] = {}
    for label, item in menu.flat_items():
        cats.setdefault(label, []).append(normalise_item(item))
    restaurant = menu.restaurant
    return {
        "restaurant": {
            "id": restaurant.id if restaurant else restaurant_id,
            "name": restaurant.name if restaurant else "",
            "is_open": restaurant.is_open if restaurant else True,
            "distance_km": restaurant.distance_km if restaurant else None,
        },
        "categories": [{"name": name, "items": items} for name, items in cats.items()],
        "page": menu.page,
        "has_more": menu.has_more,
    }


def _hu(host_user_id: object) -> str:
    return hash_user_id(str(host_user_id))[:16]


def _page_key(host: object, restaurant_id: str, address_id: str, page: int) -> str:
    return f"menu:{_hu(host)}:{restaurant_id}:{address_id}:{page}"


def _item_key(host: object, restaurant_id: str, address_id: str, item_id: str) -> str:
    return f"menuitem:{_hu(host)}:{restaurant_id}:{address_id}:{item_id}"


def _store_items(host: object, restaurant_id: str, address_id: str, items: list[Item]) -> None:
    cache.set_many(
        {_item_key(host, restaurant_id, address_id, i["id"]): i for i in items}, TTL_SECONDS
    )


def _read_page(host: object, restaurant_id: str, address_id: str, page: int) -> dict[str, Any] | None:
    value = cache.get(_page_key(host, restaurant_id, address_id, page))
    return value if isinstance(value, dict) else None


def _write_page(
    host: object, restaurant_id: str, address_id: str, page: int, value: dict[str, Any]
) -> None:
    cache.set(_page_key(host, restaurant_id, address_id, page), value, TTL_SECONDS)
    _store_items(
        host, restaurant_id, address_id, [i for c in value["categories"] for i in c["items"]]
    )


async def get_menu_page(
    gateway: FoodGateway,
    host_user_id: object,
    restaurant_id: str,
    address_id: str,
    page: int,
    *,
    refresh: bool = False,
) -> dict[str, Any]:
    if not refresh:
        hit = await sync_to_async(_read_page)(host_user_id, restaurant_id, address_id, page)
        if hit is not None:
            return hit
    menu = await gateway.menu(restaurant_id, address_id, page)
    value = normalise_menu(menu, restaurant_id)
    value["page"] = page
    await sync_to_async(_write_page)(host_user_id, restaurant_id, address_id, page, value)
    return value


async def search(
    gateway: FoodGateway,
    host_user_id: object,
    *,
    query: str,
    address_id: str,
    restaurant_id: str | None,
    veg_only: bool,
    offset: int | None,
) -> dict[str, Any]:
    found = await gateway.search_menu(query, address_id, restaurant_id, veg_only, offset)
    out: list[Item] = []
    for raw in found.items:
        entry = normalise_item(raw)
        rid = raw.restaurant_id or restaurant_id or ""
        entry["restaurant"] = {"id": rid, "name": raw.restaurant_name or ""}
        out.append(entry)
    by_restaurant: dict[str, list[Item]] = {}
    for entry in out:
        by_restaurant.setdefault(entry["restaurant"]["id"], []).append(entry)
    for rid, items in by_restaurant.items():
        if rid:
            await sync_to_async(_store_items)(host_user_id, rid, address_id, items)
    return {"items": out, "next_offset": found.next_offset}


def _read_items(host: object, restaurant_id: str, address_id: str, ids: list[str]) -> dict[str, Item]:
    keys = {i: _item_key(host, restaurant_id, address_id, i) for i in ids}
    got = cache.get_many(list(keys.values()))
    return {i: got[k] for i, k in keys.items() if k in got}


async def resolve_items(
    gateway: FoodGateway,
    host_user_id: object,
    restaurant_id: str,
    address_id: str,
    ids: list[str],
) -> dict[str, Item]:
    """Server-side price resolution for new lines. Unknown, out-of-stock or non-orderable ids
    raise MenuItemUnavailable (422) listing them."""
    wanted = list(dict.fromkeys(ids))
    found = await sync_to_async(_read_items)(host_user_id, restaurant_id, address_id, wanted)
    page = 1
    while len(found) < len(wanted) and page <= MAX_PAGES:
        value = await get_menu_page(
            gateway, host_user_id, restaurant_id, address_id, page, refresh=True
        )
        for cat in value["categories"]:
            for item in cat["items"]:
                if item["id"] in wanted:
                    found[item["id"]] = item
        if not value["has_more"]:
            break
        page += 1
    bad = [i for i in wanted if i not in found or not found[i]["orderable"]]
    if bad:
        raise MenuItemUnavailable(extra={"menu_item_ids": bad})
    return found
