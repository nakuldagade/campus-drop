"""Load tools/list fixtures. Each file holds the wire-format tool list for one server."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import mcp_types as types

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


@cache
def raw_fixture(server: str) -> dict[str, Any]:
    """The parsed fixture file (including `_provenance` and `_notes`)."""
    path = FIXTURES_DIR / f"tools_{server}.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@cache
def load_tools(server: str) -> tuple[types.Tool, ...]:
    """Tools for one server, validated as MCP `Tool` models (wire field names). Keys starting with
    `_` (per-tool `_provenance`) are fixture metadata and never go on the wire."""
    return tuple(
        types.Tool.model_validate(
            {k: v for k, v in item.items() if not k.startswith("_")}, by_alias=True
        )
        for item in raw_fixture(server)["tools"]
    )


def tool_provenance(server: str, name: str) -> str | None:
    """The `_provenance` marker of one tool in the fixture file."""
    for item in raw_fixture(server)["tools"]:
        if item["name"] == name:
            value = item.get("_provenance")
            return value if isinstance(value, str) else None
    return None


def tool_by_name(server: str, name: str) -> types.Tool | None:
    return next((t for t in load_tools(server) if t.name == name), None)
