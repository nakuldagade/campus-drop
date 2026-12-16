"""The four MCP mounts over real Streamable HTTP with the mcp SDK client."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from fake_mcp import SERVERS
from fake_mcp.fixtures import load_tools
from tests.conftest import LiveServer, issue_token


@dataclass
class Outcome:
    value: Any = None
    status: int | None = None
    retry_after: str | None = None
    rpc_code: int | None = None
    errors: list[BaseException] = field(default_factory=list)


def _leaves(exc: BaseException) -> list[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        return [leaf for inner in exc.exceptions for leaf in _leaves(inner)]
    return [exc]


async def _run(
    live: LiveServer,
    server: str,
    token: str,
    *,
    scenario: str | None = None,
    call: tuple[str, dict[str, Any]] | None = None,
) -> Outcome:
    out = Outcome()

    async def hook(response: httpx2.Response) -> None:
        if response.status_code >= 400:
            out.status = response.status_code
            out.retry_after = response.headers.get("retry-after")

    headers = {"Authorization": f"Bearer {token}"}
    if scenario:
        headers["X-Fake-Scenario"] = scenario
    try:
        async with (
            httpx2.AsyncClient(headers=headers, event_hooks={"response": [hook]}) as http,
            Client(
                streamable_http_client(f"{live.base}/{server}", http_client=http),
                mode="legacy",
                cache=None,
            ) as client,
        ):
            if call is None:
                out.value = await client.list_tools()
            else:
                out.value = await client.call_tool(*call)
    except BaseException as exc:
        out.errors = _leaves(exc)
        for leaf in out.errors:
            if isinstance(leaf, MCPError):
                out.rpc_code = leaf.code
    return out


@pytest.mark.parametrize("server", SERVERS)
async def test_tools_list_mirrors_fixture(live: LiveServer, server: str) -> None:
    out = await _run(live, server, issue_token(live.state))
    assert [t.name for t in out.value.tools] == [t.name for t in load_tools(server)]
    first = out.value.tools[0]
    assert first.input_schema == load_tools(server)[0].input_schema


async def test_missing_or_bad_token_is_http_401(live: LiveServer) -> None:
    out = await _run(live, "food", "not-a-token")
    assert out.status == 401


async def test_expired_token_is_rejected(live: LiveServer) -> None:
    token = issue_token(live.state)
    live.state.expire_access(token)
    assert (await _run(live, "im", token)).status == 401


@pytest.mark.parametrize(
    ("scenario", "status"),
    [
        ("token_expired", 401),
        ("session_revoked", 419),
        ("forbidden", 403),
        ("rate_limited", 429),
        ("server_error", 500),
        ("bad_request", 400),
    ],
)
async def test_http_scenarios(live: LiveServer, scenario: str, status: int) -> None:
    out = await _run(live, "dineout", issue_token(live.state), scenario=scenario)
    assert out.status == status
    if status == 429:
        assert out.retry_after == "30"


@pytest.mark.parametrize(
    ("scenario", "code"),
    [
        ("rpc_unauthenticated", -32001),
        ("rpc_forbidden", -32003),
        ("rpc_rate_limited", -32000),
        ("rpc_internal", -32603),
    ],
)
async def test_rpc_scenarios(live: LiveServer, scenario: str, code: int) -> None:
    out = await _run(live, "scenes", issue_token(live.state), scenario=scenario)
    assert out.status is None
    assert out.rpc_code == code


async def test_armed_scenario_fires_once_with_retry_after(live: LiveServer) -> None:
    token = issue_token(live.state)
    live.state.arm("mcp", "rate_limited", times=1, retry_after="2")
    first = await _run(live, "food", token)
    assert (first.status, first.retry_after) == (429, "2")
    second = await _run(live, "food", token)
    assert second.status is None
    assert len(second.value.tools) == 20


async def test_tools_list_pagination(live: LiveServer) -> None:
    token = issue_token(live.state)
    live.state.tools_page_size = 7
    try:
        out = await _run(live, "food", token)
        assert len(out.value.tools) == 7
        assert out.value.next_cursor == "7"
    finally:
        live.state.tools_page_size = None


async def test_call_tool_success_and_validation(live: LiveServer) -> None:
    token = issue_token(live.state)
    ok = await _run(
        live, "food", token, call=("get_food_cart", {"addressId": "addr-fixture-campus-gate1"})
    )
    assert ok.value.is_error is False
    assert ok.value.structured_content["data"]["items"] == []
    im = await _run(live, "im", token, call=("get_cart", {}))
    assert im.value.structured_content["data"]["tool"] == "get_cart"  # placeholder (no IM fake)
    bad = await _run(live, "food", token, call=("get_food_cart", {}))
    assert bad.value.is_error is True
    assert bad.value.structured_content["error"]["message"].startswith("Invalid")
    unknown = await _run(live, "food", token, call=("nope", {}))
    assert unknown.value.is_error is True


async def test_tool_level_scenarios(live: LiveServer) -> None:
    token = issue_token(live.state)
    args: tuple[str, dict[str, Any]] = ("flush_food_cart", {})
    closed = await _run(live, "food", token, scenario="tool_error", call=args)
    assert closed.value.is_error is True
    env = await _run(live, "food", token, scenario="success_false", call=args)
    assert env.value.is_error is False
    assert env.value.structured_content["success"] is False
    assert env.value.structured_content["error"]["reportId"] == "FAKE-REPORT-0001"


CAMPUS = "addr-fixture-campus-gate1"
CART = {
    "restaurantId": "rest-fx-biryani",
    "addressId": CAMPUS,
    "cartItems": [{"menu_item_id": "item-fx-veg-biryani", "quantity": 1}],
}
PLACE = {"addressId": CAMPUS, "paymentMethod": "Cash"}


def _data(out: Outcome) -> Any:
    assert out.value is not None, out.errors
    return out.value.structured_content["data"]


async def test_carts_are_per_user(live: LiveServer) -> None:
    alice, bob = issue_token(live.state), issue_token(live.state)
    await _run(live, "food", alice, call=("update_food_cart", CART))
    mine = await _run(live, "food", alice, call=("get_food_cart", {"addressId": CAMPUS}))
    theirs = await _run(live, "food", bob, call=("get_food_cart", {"addressId": CAMPUS}))
    assert len(_data(mine)["items"]) == 1
    assert _data(theirs)["items"] == []


async def test_domain_failure_is_is_error(live: LiveServer) -> None:
    token = issue_token(live.state)
    out = await _run(live, "food", token, call=("place_food_order", PLACE))
    assert out.value.is_error is True
    assert out.value.structured_content["error"]["message"] == "Cart is empty"


async def test_timeout_after_success_creates_the_order(live: LiveServer) -> None:
    token = issue_token(live.state)
    await _run(live, "food", token, call=("update_food_cart", CART))
    lost = await _run(
        live,
        "food",
        token,
        scenario="place_timeout_after_success",
        call=("place_food_order", PLACE),
    )
    assert lost.status == 504
    orders = await _run(live, "food", token, call=("get_food_orders", {"addressId": CAMPUS}))
    assert len(_data(orders)["orders"]) == 1


async def test_timeout_before_success_creates_nothing(live: LiveServer) -> None:
    token = issue_token(live.state)
    await _run(live, "food", token, call=("update_food_cart", CART))
    lost = await _run(
        live,
        "food",
        token,
        scenario="place_timeout_before_success",
        call=("place_food_order", PLACE),
    )
    assert lost.status == 504
    orders = await _run(live, "food", token, call=("get_food_orders", {"addressId": CAMPUS}))
    assert _data(orders)["orders"] == []
    # Non-placement tools pass straight through the timeout scenarios.
    cart = await _run(
        live,
        "food",
        token,
        scenario="place_timeout_before_success",
        call=("get_food_cart", {"addressId": CAMPUS}),
    )
    assert len(_data(cart)["items"]) == 1


async def test_comma_separated_scenarios(live: LiveServer) -> None:
    token = issue_token(live.state)
    out = await _run(
        live,
        "food",
        token,
        scenario="restaurant_closed, upi_unavailable",
        call=("get_payment_options", {"addressId": CAMPUS}),
    )
    assert "platforms" not in _data(out)
    search = await _run(
        live,
        "food",
        token,
        scenario="restaurant_closed,upi_unavailable",
        call=("search_restaurants", {"query": "biryani"}),
    )
    assert _data(search)["restaurants"][0]["availabilityStatus"] == "CLOSED"


async def test_armed_scenario_scoped_to_one_tool(live: LiveServer) -> None:
    token = issue_token(live.state)
    live.state.arm("mcp", "place_timeout_before_success", tool="place_food_order")
    await _run(live, "food", token, call=("update_food_cart", CART))  # not consumed here
    first = await _run(live, "food", token, call=("place_food_order", PLACE))
    assert first.status == 504
    second = await _run(live, "food", token, call=("place_food_order", PLACE))
    assert _data(second)["status"] == "PLACED"


def test_arm_endpoint_accepts_tool(client: Any) -> None:
    ok = client.post(
        "/_fake/scenario",
        json={"scenario": "payment_failed", "tool": "check_payment_status", "times": 2},
    )
    assert ok.json() == {"armed": True}
    state = client.app.state.fake
    assert state.take("mcp", "get_food_cart") is None
    armed = state.take("mcp", "check_payment_status")
    assert (armed.name, armed.remaining) == ("payment_failed", 1)
