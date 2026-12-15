"""tools/list registry (ADR 0005 §4).

- Per (connection, server), never shared between users, cached in process for 10 minutes.
- Nothing is hard-coded: wrappers declare the tools they require and fail loudly if missing.
- Arguments are validated with jsonschema (validator chosen from `$schema`, Draft 2020-12 by
  default) before any upstream call. Errors name only the JSON path and keyword, never values.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import jsonschema
import structlog
from django.utils import timezone
from jsonschema.exceptions import SchemaError

from swiggy.errors import SwiggyClientError, SwiggyToolUnavailable

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence
    from datetime import datetime

logger = structlog.get_logger("swiggy.registry")

SERVERS: tuple[str, ...] = ("food", "im", "dineout", "scenes")
TTL_SECONDS = 600.0


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str | None
    description: str | None
    input_schema: Mapping[str, Any]
    output_schema: Mapping[str, Any] | None = None
    annotations: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ServerTools:
    server: str
    tools: Mapping[str, ToolSpec]
    fetched_at: datetime
    cached: bool = False

    def require(self, name: str) -> ToolSpec:
        spec = self.tools.get(name)
        if spec is None:
            logger.error("swiggy.tool_missing", server=self.server, tool=name, status="error")
            raise SwiggyToolUnavailable()
        return spec


@dataclass
class _Entry:
    expires: float
    value: ServerTools


@dataclass
class ToolRegistry:
    ttl: float = TTL_SECONDS
    clock: Callable[[], float] = time.monotonic
    _entries: dict[tuple[str, str], _Entry] = field(default_factory=dict)
    _mutex: threading.Lock = field(default_factory=threading.Lock)

    def peek(self, connection_id: Any, server: str) -> ServerTools | None:
        with self._mutex:
            entry = self._entries.get((str(connection_id), server))
            if entry is None or entry.expires <= self.clock():
                return None
            return entry.value

    async def get(
        self,
        connection_id: Any,
        server: str,
        fetch: Callable[[], Awaitable[Sequence[ToolSpec]]],
        *,
        refresh: bool = False,
    ) -> ServerTools:
        key = (str(connection_id), server)
        if not refresh and (hit := self.peek(connection_id, server)) is not None:
            return ServerTools(hit.server, hit.tools, hit.fetched_at, cached=True)
        specs = await fetch()
        value = ServerTools(
            server=server, tools={spec.name: spec for spec in specs}, fetched_at=timezone.now()
        )
        with self._mutex:
            self._entries[key] = _Entry(self.clock() + self.ttl, value)
        return value

    def invalidate(self, connection_id: Any) -> None:
        prefix = str(connection_id)
        with self._mutex:
            for key in [k for k in self._entries if k[0] == prefix]:
                del self._entries[key]

    def clear(self) -> None:
        with self._mutex:
            self._entries.clear()


default_registry = ToolRegistry()


def invalidate_connection(connection_id: Any) -> None:
    default_registry.invalidate(connection_id)


def validate_arguments(spec: ToolSpec, arguments: Mapping[str, Any]) -> None:
    """Raise SwiggyClientError if `arguments` do not satisfy the tool's input schema."""
    schema = dict(spec.input_schema)
    cls = jsonschema.validators.validator_for(schema, default=jsonschema.Draft202012Validator)
    try:
        cls.check_schema(schema)
    except SchemaError as exc:
        logger.error("swiggy.tool_schema_invalid", tool=spec.name, status="error")
        raise SwiggyClientError() from exc
    validator = cls(schema)
    error = jsonschema.exceptions.best_match(validator.iter_errors(dict(arguments)))
    if error is not None:
        path = "/".join(str(p) for p in error.absolute_path) or "(root)"
        logger.error(
            "swiggy.tool_args_invalid",
            tool=spec.name,
            arg_path=path,
            keyword=str(error.validator),
            status="error",
        )
        raise SwiggyClientError()
