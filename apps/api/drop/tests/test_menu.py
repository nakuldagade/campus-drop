"""Menu item normalisation: default choices and their display text."""

from __future__ import annotations

from typing import Any

from drop.schemas import MenuItemOut
from drop.services.menu_cache import normalise_item
from swiggy.tools import food


def _option(option_id: str, group: str, name: str, **extra: Any) -> dict[str, Any]:
    return {"id": option_id, "groupId": group, "name": name, "inStock": 1, **extra}


def _item(*variations: dict[str, Any]) -> food.MenuItem:
    return food.MenuItem.model_validate(
        {"id": "i1", "name": "Thali", "price": 200, "inStock": 1, "variations": list(variations)}
    )


def test_default_variation_text_lists_the_default_choices() -> None:
    item = _item(
        _option("d1", "dal", "Dal Makhani", default=1),
        _option("d2", "dal", "Dal Tadka", price=20),
        _option("s1", "sweet", "Gulab Jamun", default=1),
    )
    out = MenuItemOut.model_validate(normalise_item(item))
    assert out.orderable is True
    assert out.default_variation_text == "Dal Makhani · Gulab Jamun"


def test_default_variation_text_is_null_without_defaults() -> None:
    plain = MenuItemOut.model_validate(normalise_item(_item()))
    assert plain.default_variation_text is None
    must_choose = MenuItemOut.model_validate(
        normalise_item(_item(_option("h", "size", "Half"), _option("f", "size", "Full")))
    )
    assert must_choose.orderable is False
    assert must_choose.default_variation_text is None
