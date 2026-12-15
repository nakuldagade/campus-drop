"""Fixture files: provenance marker, unique names, valid JSON Schemas, MCP Tool shape."""

from __future__ import annotations

import jsonschema
import pytest

from fake_mcp import SERVERS
from fake_mcp.fixtures import load_tools, raw_fixture, tool_by_name

EXPECTED_COUNTS = {"food": 20, "im": 16, "dineout": 11, "scenes": 15}
PLACEMENT = {
    "food": "place_food_order",
    "im": "checkout",
    "dineout": "book_table",
    "scenes": "place_event_order",
}


@pytest.mark.parametrize("server", SERVERS)
def test_provenance_is_marked_provisional(server: str) -> None:
    provenance = raw_fixture(server)["_provenance"]
    assert provenance == ("public docs, 2026-12-15, PROVISIONAL — re-record from live tools/list")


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
