"""Tool result parsing and SDK exception mapping (no network)."""

from __future__ import annotations

import json

import httpx2
import mcp_types as types
import pytest
from mcp.shared.exceptions import MCPError
from pytest_django.fixtures import Settings as SettingsWrapper

from swiggy import client
from swiggy.errors import (
    SwiggyAuthExpired,
    SwiggyClientError,
    SwiggyRateLimited,
    SwiggyScopeError,
    SwiggyToolError,
    SwiggyUpstreamError,
)


def _result(
    *, structured: object = None, text: str | None = None, is_error: bool = False
) -> types.CallToolResult:
    content: list[types.ContentBlock] = (
        [types.TextContent(type="text", text=text)] if text is not None else []
    )
    return types.CallToolResult(content=content, structured_content=structured, is_error=is_error)


def test_structured_content_wins_and_merges_with_text() -> None:
    res = _result(structured={"success": True, "data": {"a": 1}}, text='{"other": 1}')
    assert client.parse_tool_result(res) == {"other": 1, "success": True, "data": {"a": 1}}
    same = _result(structured={"a": 1}, text='{"a": 1}')
    assert client.parse_tool_result(same) == {"a": 1}
    not_json = _result(structured={"a": 1}, text="hello")
    assert client.parse_tool_result(not_json) == {"a": 1}


def test_slots_only_in_structured_content_live_dineout_shape() -> None:
    """Live 2026-12-16: get_available_slots text JSON holds only a message."""
    bare = _result(
        structured={"slots": [{"slotId": 1}]},
        text='{"restaurantId": "r", "message": "Found 1 available slot(s)"}',
    )
    assert client.parse_tool_result(bare) == {
        "restaurantId": "r",
        "message": "Found 1 available slot(s)",
        "slots": [{"slotId": 1}],
    }
    enveloped = _result(
        structured={"slots": [{"slotId": 1}]},
        text='{"success": true, "data": {"message": "Found 1"}}',
    )
    assert client.parse_tool_result(enveloped) == {
        "success": True,
        "data": {"message": "Found 1", "slots": [{"slotId": 1}]},
    }
    failed = _result(structured={"slots": []}, text='{"success": false, "error": {"message": "x"}}')
    with pytest.raises(SwiggyToolError):
        client.parse_tool_result(failed)


def test_first_text_block_json_then_raw_text_then_empty() -> None:
    assert client.parse_tool_result(_result(text=json.dumps({"data": [1]}))) == {"data": [1]}
    assert client.parse_tool_result(_result(text="plain words")) == "plain words"
    assert client.parse_tool_result(_result()) is None


def test_non_text_first_block_is_dumped() -> None:
    res = types.CallToolResult(
        content=[types.ImageContent(type="image", data="AAAA", mime_type="image/png")]
    )
    assert client.parse_tool_result(res)["type"] == "image"


def test_success_false_envelope_is_terminal_tool_error() -> None:
    res = _result(
        structured={
            "success": False,
            "error": {"message": "Restaurant is closed", "reportId": "RPT-9", "reportHint": "h"},
        }
    )
    with pytest.raises(SwiggyToolError) as info:
        client.parse_tool_result(res)
    assert info.value.report_id == "RPT-9"
    assert info.value.detail == "This restaurant is closed now."
    assert "reportHint" not in str(info.value.extra)


@pytest.mark.parametrize(
    "res",
    [
        _result(text="Minimum order not met", is_error=True),
        _result(structured={"error": "Minimum order not met"}, is_error=True),
        _result(structured={"success": False}, is_error=False),
        _result(structured=["unexpected"], is_error=True),
    ],
)
def test_is_error_variants(res: types.CallToolResult) -> None:
    with pytest.raises(SwiggyToolError):
        client.parse_tool_result(res)


def test_map_exception_unwraps_nested_groups() -> None:
    observed = client.HttpObservation(status=429, retry_after="4")
    group = ExceptionGroup("tg", [ExceptionGroup("inner", [MCPError(-32603, "x")])])
    err = client.map_exception(group, observed)
    assert isinstance(err, SwiggyRateLimited)
    assert err.retry_after == 4


def test_map_exception_branches() -> None:
    none = client.HttpObservation()
    assert isinstance(client.map_exception(MCPError(-32001, "x"), none), SwiggyAuthExpired)
    assert isinstance(client.map_exception(MCPError(-32003, "x"), none), SwiggyScopeError)
    assert isinstance(client.map_exception(MCPError(-32602, "x"), none), SwiggyClientError)
    passthrough = SwiggyToolError("closed")
    assert client.map_exception(ExceptionGroup("g", [passthrough]), none) is passthrough
    http_only = client.map_exception(RuntimeError("x"), client.HttpObservation(status=401))
    assert isinstance(http_only, SwiggyAuthExpired)
    connect = client.map_exception(httpx2.ConnectError("refused"), none)
    assert isinstance(connect, SwiggyUpstreamError)
    assert not connect.timeout
    slow = client.map_exception(ExceptionGroup("g", [httpx2.ReadTimeout("slow")]), none)
    assert isinstance(slow, SwiggyUpstreamError)
    assert slow.timeout


def test_unknown_server_rejected(settings: SettingsWrapper) -> None:
    with pytest.raises(ValueError, match="unknown Swiggy MCP server"):
        client._server_url("payments")


def test_fake_headers_refused_in_live_mode(settings: SettingsWrapper) -> None:
    settings.MCP_MODE = "live"
    with pytest.raises(ValueError, match="only allowed in MCP_MODE=fake"):
        client.SwiggyMcp("u", extra_headers={"X-Fake-Scenario": "rate_limited"})
