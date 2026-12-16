"""Fixture files: provenance marker, unique names, valid JSON Schemas, MCP Tool shape."""

from __future__ import annotations

from typing import Any

import jsonschema
import pytest

from fake_mcp import SERVERS
from fake_mcp.fixtures import load_tools, raw_fixture, tool_by_name, tool_provenance

EXPECTED_COUNTS = {"food": 20, "im": 16, "dineout": 11, "scenes": 15}
PLACEMENT = {
    "food": "place_food_order",
    "im": "checkout",
    "dineout": "book_table",
    "scenes": "place_event_order",
}


LIVE = "live tools/list via /mcp, transcribed 2026-12-16"
PROVISIONAL = "public docs, 2026-12-15, PROVISIONAL - re-record from live tools/list"
# docs/swiggy-live-tools-2026-12-16.md: every tool in its Food, Dineout and Scenes tables.
LIVE_TOOLS = {
    "food": {
        "search_restaurants",
        "search_menu",
        "get_restaurant_menu",
        "update_food_cart",
        "get_food_cart",
        "flush_food_cart",
        "fetch_food_coupons",
        "apply_food_coupon",
        "get_payment_options",
        "place_food_order",
        "check_payment_status",
        "confirm_order",
        "get_food_orders",
        "get_food_order_details",
        "track_food_order",
        "get_addresses",
    },
    "dineout": {
        "search_restaurants_dineout",
        "get_restaurant_details",
        "get_available_slots",
        "book_table",
        "create_cart",
        "get_booking_status",
        "check_payment_status",
        "confirm_order",
    },
    "scenes": {
        "discover_events",
        "get_events_collection",
        "search_events",
        "get_event_details",
        "list_event_shows",
        "create_event_cart",
        "get_payment_options",
        "place_event_order",
        "get_event_booking_status",
        "check_payment_status",
        "confirm_order",
    },
}


def test_instamart_stays_provisional() -> None:
    assert raw_fixture("im")["_provenance"] == (
        "public docs, 2026-12-15, PROVISIONAL — re-record from live tools/list"
    )


@pytest.mark.parametrize("server", ["food", "dineout", "scenes"])
def test_live_tools_carry_live_provenance(server: str) -> None:
    names = {t.name for t in load_tools(server)}
    assert LIVE_TOOLS[server] <= names
    for name in names:
        expected = LIVE if name in LIVE_TOOLS[server] else PROVISIONAL
        assert tool_provenance(server, name) == expected
    assert tool_provenance(server, "no_such_tool") is None


def test_provenance_never_goes_on_the_wire() -> None:
    for tool in load_tools("food"):
        assert "_provenance" not in tool.model_dump(by_alias=True)


@pytest.mark.parametrize(
    ("server", "tool", "required"),
    [
        ("food", "get_restaurant_menu", ["restaurantId", "addressId"]),
        ("food", "update_food_cart", ["restaurantId", "cartItems"]),
        ("food", "place_food_order", ["addressId"]),
        ("food", "check_payment_status", ["paasId"]),
        (
            "dineout",
            "book_table",
            [
                "restaurantId",
                "slotId",
                "itemId",
                "reservationTime",
                "guestCount",
                "latitude",
                "longitude",
            ],
        ),
        ("scenes", "get_payment_options", ["cartKey"]),
        ("scenes", "place_event_order", ["cartKey", "paymentMethod"]),
    ],
)
def test_live_required_arguments(server: str, tool: str, required: list[str]) -> None:
    spec = tool_by_name(server, tool)
    assert spec is not None
    assert spec.input_schema["required"] == required


def _props(server: str, tool: str) -> dict[str, Any]:
    spec = tool_by_name(server, tool)
    assert spec is not None
    return dict(spec.input_schema["properties"])


def test_live_bounds_and_enums() -> None:
    search = tool_by_name("food", "search_restaurants")
    assert search is not None
    assert search.input_schema["additionalProperties"] is True
    props = _props("food", "search_restaurants")
    assert props["query"]["maxLength"] == 256
    assert props["addressId"]["pattern"] == "^[A-Za-z0-9_-]+$"
    assert props["offset"]["maximum"] == 10000
    assert _props("food", "get_restaurant_menu")["pageSize"]["maximum"] == 8
    assert _props("food", "place_food_order")["paymentMethod"]["enum"] == ["Cash", "UPI"]
    assert _props("food", "get_food_orders")["orderCount"]["maximum"] == 15
    assert _props("dineout", "search_restaurants_dineout")["limit"]["maximum"] == 30
    assert _props("scenes", "create_event_cart")["guestCount"]["maximum"] == 20
    item = _props("food", "update_food_cart")["cartItems"]["items"]
    assert item["required"] == ["menu_item_id", "quantity"]
    assert item["properties"]["addons"]["items"]["required"] == ["choice_id", "group_id"]


@pytest.mark.parametrize("server", SERVERS)
def test_tools_are_unique_valid_and_complete(server: str) -> None:
    tools = load_tools(server)
    names = [t.name for t in tools]
    assert len(names) == len(set(names)) == EXPECTED_COUNTS[server]
    for tool in tools:
        assert tool.input_schema["type"] == "object"
        jsonschema.Draft202012Validator.check_schema(tool.input_schema)
        assert tool.description


@pytest.mark.parametrize("server", SERVERS)
def test_placement_tool_present_with_exact_name(server: str) -> None:
    assert tool_by_name(server, PLACEMENT[server]) is not None


def test_food_order_lookup_tool_for_check_then_retry() -> None:
    tool = tool_by_name("food", "get_food_orders")
    assert tool is not None
    assert tool.input_schema["required"] == ["addressId"]


def test_unknown_tool_is_none() -> None:
    assert tool_by_name("food", "no_such_tool") is None


def test_fixtures_contain_no_real_looking_contact_data() -> None:
    for server in SERVERS:
        text = str(raw_fixture(server))
        assert "@" not in text.replace("@example", "")
        assert "+91" not in text.replace("no +91", "")
