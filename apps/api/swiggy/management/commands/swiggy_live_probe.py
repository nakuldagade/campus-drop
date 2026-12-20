"""Record the SHAPE of live Swiggy responses so the open field questions can be answered.

Read-only by construction: only the tools in READ_ONLY are ever called, and none of them places,
books, changes or cancels anything. The output is field names and types. Values are never
printed, except for a few keys that hold a status word, never a name, address, id or amount.

Run it after a human has connected Swiggy in the app (OAuth is human only):

    MCP_MODE=live uv run python manage.py swiggy_live_probe --email you@example.edu
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.models import User
from swiggy.client import SwiggyMcp
from swiggy.tools import food

# Every tool this command may call. All are reads. Keep it that way.
READ_ONLY = (
    "get_addresses",
    "search_restaurants",
    "get_restaurant_menu",
    "get_food_orders",
    "track_food_order",
)

# Keys whose value is a status word (safe to print). Everything else prints as a type only.
STATUS_KEYS = frozenset(
    {"status", "orderStatus", "state", "deliveryStatus", "paymentStatus", "availabilityStatus"}
)


def _shape_list(value: list[Any], key: str, depth: int) -> Any:
    if not value:
        return "[] (empty)"
    merged: dict[str, Any] = {}
    for item in value[:5]:
        outline = shape(item, key=key, depth=depth + 1)
        if not isinstance(outline, dict):
            return [f"{len(value)} x {outline}"]
        for name, sub in outline.items():
            merged.setdefault(name, sub)
    return [f"{len(value)} x", merged] if merged else [f"{len(value)} x ?"]


def shape(value: Any, *, key: str = "", depth: int = 0) -> Any:
    """A value-free outline of a JSON payload: types for scalars, merged shapes for lists."""
    if isinstance(value, Mapping):
        if depth > 6:
            return "{...}"
        return {k: shape(v, key=str(k), depth=depth + 1) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return _shape_list(value, key, depth)
    if value is None:
        return "null"
    if key in STATUS_KEYS and isinstance(value, str):
        return f"str = {value!r}"
    return type(value).__name__


def render(outline: Any, indent: int = 0) -> list[str]:
    pad = "  " * indent
    if isinstance(outline, dict):
        lines: list[str] = []
        for k, v in outline.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}{k}:")
                lines.extend(render(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {v}")
        return lines
    if isinstance(outline, list):
        lines = []
        for item in outline:
            if isinstance(item, (dict, list)):
                lines.extend(render(item, indent))
            else:
                lines.append(f"{pad}{item}")
        return lines
    return [f"{pad}{outline}"]


class Command(BaseCommand):
    help = "Print the field names and types of live Swiggy read-only responses (no values)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--email", required=True, help="A user who has connected Swiggy.")
        parser.add_argument("--query", default="thali", help="Restaurant search text.")

    def handle(self, *args: Any, **options: Any) -> None:
        user = User.objects.filter(email__iexact=options["email"]).first()
        if user is None:
            raise CommandError("No such user.")
        self.stdout.write(f"MCP_MODE={settings.MCP_MODE}  base={settings.SWIGGY_MCP_BASE}")
        if settings.MCP_MODE != "live":
            self.stdout.write(
                self.style.WARNING("Not live: this prints the fake server's shapes, not Swiggy's.")
            )
        async_to_sync(self._probe)(user.pk, options["query"])

    def _section(self, tool: str, payload: Any) -> None:
        if tool not in READ_ONLY:  # a write tool must never reach this command
            raise RuntimeError(f"{tool} is not a read-only tool")
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n== {tool} =="))
        for line in render(shape(payload)):
            self.stdout.write(line)

    async def _probe(self, user_id: Any, query: str) -> None:
        mcp = SwiggyMcp(user_id)
        addresses = await mcp.call_tool("food", "get_addresses", {"page": 1, "pageSize": 10})
        self._section("get_addresses", addresses)
        page = await food.get_addresses(mcp)
        if not page.addresses:
            self.stdout.write("No saved address, so the tools that need one are skipped.")
            return
        address_id = page.addresses[0].id

        found = await mcp.call_tool(
            "food", "search_restaurants", {"query": query, "addressId": address_id}
        )
        self._section("search_restaurants", found)
        parsed = await food.search_restaurants(mcp, query=query, address_id=address_id)
        if parsed.restaurants:
            menu = await mcp.call_tool(
                "food",
                "get_restaurant_menu",
                {"restaurantId": parsed.restaurants[0].id, "addressId": address_id},
            )
            self._section("get_restaurant_menu", menu)

        orders = await mcp.call_tool(
            "food",
            "get_food_orders",
            {"addressId": address_id, "activeOnly": False, "orderCount": 3},
        )
        self._section("get_food_orders", orders)

        tracking = await mcp.call_tool("food", "track_food_order", {})
        self._section("track_food_order", tracking)
