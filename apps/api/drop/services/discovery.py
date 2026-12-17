"""Swiggy discovery (#3-#6, #11): saved addresses, restaurant search, menus. Nothing is stored
except the short menu cache; upstream values are passed through, never invented."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async

from core.models import User
from drop.gateway import get_gateway
from drop.services import menu_cache, rooms, views
from swiggy.errors import SwiggyNotConnected, SwiggyReauthRequired

if TYPE_CHECKING:
    from swiggy.tools import food

CAMPUS_HINT = "Pick the saved Swiggy address at SVKM DJSCE Gate 1."
DEFAULT_RADIUS_M = 3000
DEFAULT_MATCH_M = 300
SEARCH_PAGE = 10


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    """Haversine distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    )
    return round(2 * 6_371_000 * math.asin(math.sqrt(a)))


def _campus(user: User) -> tuple[int, int, tuple[float, float] | None]:
    """(restaurant radius, address match radius, campus coordinates)."""
    user = User.objects.select_related("section__campus").get(pk=user.pk)
    if user.section is None:
        return DEFAULT_RADIUS_M, DEFAULT_MATCH_M, None
    campus = user.section.campus
    coords = (
        (float(campus.latitude), float(campus.longitude))
        if campus.latitude is not None and campus.longitude is not None
        else None
    )
    return campus.restaurant_radius_m, campus.address_match_radius_m, coords


async def addresses(user: User, page: int) -> dict[str, Any]:
    result = await get_gateway(user.pk).addresses(page)
    _, match_radius, coords = await sync_to_async(_campus)(user)
    rows = []
    for address in result.addresses:
        metres = None
        if coords and address.lat is not None and address.lng is not None:
            metres = distance_m(coords[0], coords[1], address.lat, address.lng)
        rows.append(
            {
                "id": address.id,
                "label": address.label,
                "summary": address.summary,
                "is_default": address.id == result.default_address_id,
                "distance_m": metres,
                "near_campus": None if metres is None else metres <= match_radius,
            }
        )
    return {
        "addresses": rows,
        "page": page,
        "has_more": result.pagination.has_more,
        "campus_hint": CAMPUS_HINT,
    }


def _restaurant(item: food.Restaurant) -> dict[str, Any]:
    veg = (item.model_extra or {}).get("isPureVeg")
    return {
        "id": item.id,
        "name": item.name,
        "cuisines": item.cuisines,
        "rating_text": None if item.rating is None else str(item.rating),
        "eta_text": item.eta_text,
        "distance_text": None if item.distance_km is None else f"{item.distance_km} km",
        "cost_for_two_text": item.cost_for_two_text,
        "veg_only": veg if isinstance(veg, bool) else None,
    }


async def restaurants(user: User, q: str, address_id: str, offset: int) -> dict[str, Any]:
    radius, _, _ = await sync_to_async(_campus)(user)
    result = await get_gateway(user.pk).search_restaurants(q, address_id, offset or None)
    shown = [
        _restaurant(r)
        for r in result.restaurants
        if r.is_open and r.distance_km is not None and r.distance_km * 1000 <= radius
    ]
    return {
        "restaurants": shown,
        "next_offset": result.next_offset,
        "radius_m": radius,
        "powered_by_swiggy": True,
    }


async def menu(user: User, restaurant_id: str, address_id: str, page: int) -> dict[str, Any]:
    value = await menu_cache.get_menu_page(
        get_gateway(user.pk), user.pk, restaurant_id, address_id, page
    )
    return {**value, "powered_by_swiggy": True}


async def menu_search(
    user: User,
    *,
    q: str,
    address_id: str,
    restaurant_id: str | None,
    veg_only: bool,
    offset: int,
) -> dict[str, Any]:
    result = await menu_cache.search(
        get_gateway(user.pk),
        user.pk,
        query=q,
        address_id=address_id,
        restaurant_id=restaurant_id,
        veg_only=veg_only,
        offset=offset or None,
    )
    return {**result, "powered_by_swiggy": True}


def _room_for_menu(user: User, code: str) -> Any:
    room = views.load_room(user, code)
    views.require_member(room, user)
    return room


async def room_menu(user: User, code: str, page: int, q: str | None) -> dict[str, Any]:
    """The room's restaurant menu through the HOST's connection, for members without Swiggy."""
    room = await sync_to_async(_room_for_menu)(user, code)
    gateway = rooms.host_gateway(room)
    try:
        if q:
            found = await menu_cache.search(
                gateway,
                room.host_id,
                query=q,
                address_id=room.address_id,
                restaurant_id=room.restaurant_id,
                veg_only=False,
                offset=(page - 1) * SEARCH_PAGE or None,
            )
            value = {
                "restaurant": {
                    "id": room.restaurant_id,
                    "name": room.restaurant_name,
                    "is_open": True,
                },
                "categories": [{"name": "Search results", "items": found["items"]}],
                "page": page,
                "has_more": found["next_offset"] is not None,
            }
        else:
            value = await menu_cache.get_menu_page(
                gateway, room.host_id, room.restaurant_id, room.address_id, page
            )
    except (SwiggyNotConnected, SwiggyReauthRequired):
        raise SwiggyReauthRequired(rooms.HOST_RECONNECT) from None
    return {**value, "powered_by_swiggy": True}
