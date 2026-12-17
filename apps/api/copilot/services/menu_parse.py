"""Tolerant parsing of Food menu payloads for planning (docs/swiggy-live-samples-2026-12-16.md).

Rules from the live samples:
- Prices are rupee numbers; converted to paise with Decimal (swiggy.tools.money.to_paise).
- `inStock` is 1 or absent; absent means not confirmed in stock, so the item is skipped.
- Variation prices are additive. Each group must have one `default: 1` choice that is in stock
  (`inStock` 1; absent = not confirmed, so unusable); the plan
  price is base + the defaults' prices (missing price = ₹0). No default → not orderable.
  Both shapes are handled: grouped (`variantsV2`/`variations` = [{group_id, variations: [...]}])
  and the legacy flat list (`variations` = [{id, groupId, price?, default?, inStock?}]).
- Items that need addons (`minAddons > 0` on any addon group) are skipped.
"""

from __future__ import annotations

from typing import Any

from swiggy.errors import SwiggyClientError
from swiggy.tools.money import to_paise


def _truthy(value: Any) -> bool:
    return value is True or (
        isinstance(value, int | float) and not isinstance(value, bool) and value >= 1
    )


def _in_stock(raw: dict[str, Any]) -> bool:
    return _truthy(raw.get("inStock", raw.get("in_stock")))


def _price(value: Any) -> int:
    if value is None or value == "":
        return 0
    return to_paise(value)


def _groups(item: dict[str, Any]) -> list[list[dict[str, Any]]] | None:
    """Variation groups as lists of choices. None when the shape is unusable."""
    if item.get("variantsV2") or item.get("variants_v2"):
        return None  # the rooms service cannot order these (MenuItem.orderable)
    groups: dict[str, list[dict[str, Any]]] = {}
    for field in ("variations",):
        raw = item.get(field)
        if not isinstance(raw, list):
            continue
        for entry in raw:
            if not isinstance(entry, dict):
                return None
            nested = entry.get("variations")
            if isinstance(nested, list):  # grouped shape
                gid = str(entry.get("group_id") or entry.get("groupId") or entry.get("id") or "")
                groups.setdefault(f"{field}:{gid}", []).extend(
                    v for v in nested if isinstance(v, dict)
                )
            else:  # legacy flat shape
                gid = str(entry.get("groupId") or entry.get("group_id") or "")
                groups.setdefault(f"{field}:{gid}", []).append(entry)
    return list(groups.values())


def plan_price_paise(item: dict[str, Any]) -> int | None:
    """Base price plus default variation prices, or None if the item is not plannable."""
    if not _in_stock(item):
        return None
    addons = item.get("addons")
    if isinstance(addons, list):
        for group in addons:
            if isinstance(group, dict) and _truthy(group.get("minAddons", 0)):
                return None
    try:
        total = to_paise(item.get("price", item.get("finalPrice")))
        groups = _groups(item)
        if groups is None:
            return None
        for choices in groups:
            default = next((c for c in choices if _truthy(c.get("default")) and _in_stock(c)), None)
            if default is None:
                return None
            total += _price(default.get("price"))
    except (ValueError, SwiggyClientError):  # not a money amount, or sub-paise
        return None
    return total if total > 0 else None


def item_id(item: dict[str, Any]) -> str | None:
    for key in ("menu_item_id", "id", "itemId", "menuItemId"):
        value = item.get(key)
        if isinstance(value, str | int) and not isinstance(value, bool) and str(value):
            return str(value)
    return None


def is_veg(item: dict[str, Any]) -> bool | None:
    value = item.get("isVeg", item.get("is_veg"))
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value == 1
    return None


def menu_items(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(category "Cat · Sub", raw item) for get_restaurant_menu categories."""
    out: list[tuple[str, dict[str, Any]]] = []

    def walk(cat: dict[str, Any], prefix: str) -> None:
        name = str(cat.get("name") or "")
        label = f"{prefix} · {name}" if prefix else name
        out.extend((label, item) for item in cat.get("items") or [] if isinstance(item, dict))
        for sub in cat.get("subcategories") or []:
            if isinstance(sub, dict):
                walk(sub, label)

    for cat in data.get("categories") or []:
        if isinstance(cat, dict):
            walk(cat, "")
    return out


def as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None
