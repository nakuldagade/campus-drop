"""Stateful fake behaviour for tools/call, per fake user (MCP_MODE=fake only).

Each handler takes validated arguments and a CallContext and returns the `data` object of the
`{success: true, data}` envelope, or raises ToolFailureError (rendered as an isError result).
Scenario names come from the X-Fake-Scenario header (comma-separated) or from armed scenarios.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fake_mcp.domain.world import World

DOMAIN_SCENARIOS = frozenset(
    {
        "cart_changed",
        "restaurant_closed",
        "item_out_of_stock",
        "upi_unavailable",
        "payment_failed",
        "payment_refund_initiated",
        "payment_stuck_pending",
        "payment_needs_confirm",
        "place_timeout_after_success",
        "place_timeout_before_success",
    }
)
PLACEMENT_TOOLS = frozenset({"place_food_order", "book_table", "place_event_order"})


class ToolFailureError(Exception):
    """A domain failure: HTTP 200 with isError (or `success:false` when envelope=True)."""

    def __init__(self, message: str, *, report_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.report_id = report_id


@dataclass
class CallContext:
    server: str
    world: World
    scenarios: frozenset[str]
    now: float  # epoch seconds
    polls_to_success: int = 2

    def has(self, scenario: str) -> bool:
        return scenario in self.scenarios


Handler = Callable[[dict[str, Any], CallContext], dict[str, Any]]


def handlers(server: str) -> dict[str, Handler]:
    from fake_mcp.domain import dineout, food, payments, scenes  # noqa: PLC0415

    table: dict[str, dict[str, Handler]] = {
        "food": {**food.HANDLERS, **payments.HANDLERS},
        "dineout": {**dineout.HANDLERS, **payments.HANDLERS},
        "scenes": {**scenes.HANDLERS, **payments.HANDLERS},
        "im": {},
    }
    return table.get(server, {})


def dispatch(tool: str, args: dict[str, Any], ctx: CallContext) -> dict[str, Any] | None:
    """Run the stateful handler, or None when the tool has no fake behaviour (placeholder)."""
    handler = handlers(ctx.server).get(tool)
    if handler is None:
        return None
    return handler(args, ctx)
