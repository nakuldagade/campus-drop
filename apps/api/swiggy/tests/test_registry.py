"""Registry cache (TTL, per connection, refresh) and jsonschema argument validation."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from structlog.testing import capture_logs

from swiggy.errors import SwiggyClientError, SwiggyToolUnavailable
from swiggy.registry import ToolRegistry, ToolSpec, validate_arguments

CART = ToolSpec(
    name="get_food_cart",
    title=None,
    description="cart",
    input_schema={
        "type": "object",
        "properties": {"addressId": {"type": "string"}, "page": {"type": "number", "maximum": 5}},
        "required": ["addressId"],
    },
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_cache_hit_until_ttl_then_refetch() -> None:
    clock = Clock()
    reg = ToolRegistry(ttl=600, clock=clock)
    fetches = 0

    async def fetch() -> Sequence[ToolSpec]:
        nonlocal fetches
        fetches += 1
        return [CART]

    first = await reg.get("conn-1", "food", fetch)
    assert (first.cached, fetches) == (False, 1)
    second = await reg.get("conn-1", "food", fetch)
    assert (second.cached, fetches) == (True, 1)
    assert second.fetched_at == first.fetched_at
    clock.now += 599
    assert (await reg.get("conn-1", "food", fetch)).cached
    clock.now += 2
    assert not (await reg.get("conn-1", "food", fetch)).cached
    assert fetches == 2


async def test_cache_is_per_connection_and_server_and_refresh_bypasses() -> None:
    reg = ToolRegistry()
    fetches: list[str] = []

    def fetcher(tag: str):  # type: ignore[no-untyped-def]
        async def fetch() -> Sequence[ToolSpec]:
            fetches.append(tag)
            return [CART]

        return fetch

    await reg.get("conn-1", "food", fetcher("a"))
    await reg.get("conn-2", "food", fetcher("b"))
    await reg.get("conn-1", "im", fetcher("c"))
    await reg.get("conn-1", "food", fetcher("d"), refresh=True)
    assert fetches == ["a", "b", "c", "d"]
    reg.invalidate("conn-1")
    assert reg.peek("conn-1", "food") is None
    assert reg.peek("conn-2", "food") is not None
    reg.clear()
    assert reg.peek("conn-2", "food") is None


async def test_require_missing_tool_is_loud() -> None:
    reg = ToolRegistry()

    async def fetch() -> Sequence[ToolSpec]:
        return [CART]

    listing = await reg.get("c", "food", fetch)
    assert listing.require("get_food_cart") is CART
    with capture_logs() as logs, pytest.raises(SwiggyToolUnavailable):
        listing.require("place_food_order_v9")
    assert logs[0]["log_level"] == "error"
    assert logs[0]["tool"] == "place_food_order_v9"


def test_validate_arguments_accepts_and_rejects_without_values_in_logs() -> None:
    validate_arguments(CART, {"addressId": "addr-1"})
    with capture_logs() as logs, pytest.raises(SwiggyClientError):
        validate_arguments(CART, {"addressId": "SECRET-ADDRESS", "page": 9})
    assert logs[0]["arg_path"] == "page"
    assert logs[0]["keyword"] == "maximum"
    assert "SECRET-ADDRESS" not in str(logs)
    with pytest.raises(SwiggyClientError):
        validate_arguments(CART, {})


def test_validator_follows_declared_schema_dialect() -> None:
    draft7 = ToolSpec(
        name="t",
        title=None,
        description=None,
        input_schema={
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": {"n": {"type": "integer", "exclusiveMinimum": 0}},
        },
    )
    validate_arguments(draft7, {"n": 1})
    with pytest.raises(SwiggyClientError):
        validate_arguments(draft7, {"n": 0})


def test_invalid_schema_is_a_client_error() -> None:
    broken = ToolSpec(name="t", title=None, description=None, input_schema={"type": "nonsense"})
    with pytest.raises(SwiggyClientError):
        validate_arguments(broken, {})


async def test_concurrent_misses_share_one_fetch() -> None:
    import asyncio

    reg = ToolRegistry()
    fetches = 0
    gate = asyncio.Event()

    async def fetch() -> Sequence[ToolSpec]:
        nonlocal fetches
        fetches += 1
        await gate.wait()
        return [CART]

    tasks = [asyncio.create_task(reg.get("conn-a", "food", fetch)) for _ in range(5)]
    await asyncio.sleep(0)
    gate.set()
    results = await asyncio.gather(*tasks)
    assert fetches == 1
    assert [r.cached for r in results].count(False) == 1
    other = await reg.get("conn-b", "food", fetch)  # other users never share a flight or entry
    assert not other.cached
    assert fetches == 2
    reg.invalidate("conn-a")
    reg.clear()
    assert reg.peek("conn-b", "food") is None
