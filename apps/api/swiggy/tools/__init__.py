"""Typed wrappers over Swiggy MCP tools (one module per server).

- Every wrapper is declared as a `ToolRef(server, name, retry_class)`; the retry class is fixed per
  tool (ADR 0006): reads and absolute-state cart mutations are "safe", placements and cart
  creation are "never".
- Arguments are validated against the user's cached tools/list schema by `SwiggyMcp.call_tool`;
  a tool missing from that user's tools/list raises SwiggyToolUnavailable and logs an error.
- Results: the `data` object of the `{success, data}` envelope (or the bare payload) is parsed
  into Pydantic models with `extra="allow"`. Money fields are integer paise.
- A payload that does not parse raises SwiggyUpstreamError after the call; it is logged with the
  tool name and the number of errors only (never values).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from swiggy.errors import SwiggyUpstreamError

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from swiggy.client import SwiggyMcp
    from swiggy.registry import ServerTools
    from swiggy.retry import RetryClass

logger = structlog.get_logger("swiggy.tools")


class ToolModel(BaseModel):
    """Tolerant output model: unknown keys are kept, names accept camelCase or snake_case."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)


@dataclass(frozen=True)
class ToolRef:
    server: str
    name: str
    retry_class: RetryClass

    async def call(self, mcp: SwiggyMcp, arguments: Mapping[str, Any] | None = None) -> Any:
        args = {k: v for k, v in (arguments or {}).items() if v is not None}
        return await mcp.call_tool(self.server, self.name, args, retry_class=self.retry_class)


TOOLS: dict[tuple[str, str], ToolRef] = {}


def tool(server: str, name: str, retry_class: RetryClass) -> ToolRef:
    ref = ToolRef(server, name, retry_class)
    TOOLS[(server, name)] = ref
    return ref


def unwrap(payload: Any) -> dict[str, Any]:
    """The `data` object of a `{success: true, data}` envelope, or the payload itself."""
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict):
            return data
        return payload
    raise SwiggyUpstreamError()


def parse[M: BaseModel](model: type[M], payload: Any, *, tool_name: str) -> M:
    try:
        return model.model_validate(unwrap(payload))
    except ValidationError as exc:
        # Field paths and error types only: never the input values (payload-free logs).
        fields = [
            ".".join(str(p) for p in err["loc"][:6]) + ":" + err["type"]
            for err in exc.errors(include_input=False, include_url=False)[:8]
        ]
        logger.error(
            "swiggy.parse_failed",
            tool=tool_name,
            error_count=exc.error_count(),
            fields=fields,
            status="error",
        )
        raise SwiggyUpstreamError() from None


async def ensure_tools(mcp: SwiggyMcp, server: str, names: Iterable[str]) -> ServerTools:
    """Fail loudly (SwiggyToolUnavailable + error log) if any tool a flow needs is missing from
    this user's tools/list. Call it before starting a multi-step flow."""
    listing = await mcp.list_tools(server)
    for name in names:
        listing.require(name)
    return listing
