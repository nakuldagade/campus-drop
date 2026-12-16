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

# Named scenarios (docs/plans/M1-plan.md lane A4, M3-plan.md lane A3, ADRs 0012/0016).
DOMAIN_SCENARIOS = frozenset(
    {
        # Food
        "cart_changed",  # pre-place re-read differs; place rejects; UPI status CART_CHANGED
        "closed_restaurant",
        "item_out_of_stock",
        "upi_unavailable",  # get_payment_options without `platforms` (agentic not eligible)
        "no_saved_address",  # get_addresses returns the live empty shape
        "place_timeout_created",  # order created, response lost (504)
        "place_timeout_not_created",  # 504, nothing created
        "place_lookup_fails",  # get_food_orders answers 500
        "place_rejected_min_order",  # success:false "Minimum order value not met"
        # Payments (all servers)
        "upi_pending_then_paid",  # the default: PENDING for N checks, then SUCCESS
        "upi_failed",
        "upi_refund_initiated",
        "upi_pending_forever",
        "upi_requires_confirmation",
        "scenes_upi_pending_then_paid",
        "scenes_upi_failed",
        # Dineout
        "book_timeout_with_order_id",  # booking made; response carries orderId, status unknown
        "book_timeout_no_order_id",  # booking made, response lost (504)
    }
)
PLACEMENT_TOOLS = frozenset({"place_food_order", "book_table", "place_event_order"})
# Scenario → (tools it applies to, gate behaviour). "created": run the tool, then answer 504.
TIMEOUT_CREATED = {
    "place_timeout_created": frozenset({"place_food_order"}),
    "book_timeout_no_order_id": frozenset({"book_table"}),
}
TIMEOUT_NOT_CREATED = {"place_timeout_not_created": PLACEMENT_TOOLS}
HTTP_500_FOR = {"place_lookup_fails": frozenset({"get_food_orders"})}


# A handler may return this key: its value becomes structuredContent and the rest goes to the
# text block (live Dineout get_available_slots does this).
STRUCTURED_KEY = "_structured_content"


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
    track_step_seconds: float = 15.0
    public_base: str = "http://localhost:8765"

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
