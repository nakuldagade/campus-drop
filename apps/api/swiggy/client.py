"""Swiggy MCP client over Streamable HTTP (ADR 0005), built on the `mcp` 2.x SDK.

- One transport per (user connection, server, call); never shared across users or requests.
  The Bearer header is fixed when the transport is created, so after any refresh (or a 401 /
  -32001) the transport is closed and a NEW one is built.
- 401 / -32001: refresh once, rebuild, resend once (safe classes). A second 401 is terminal.
  Placement tools (retry_class="never") are never resent: after the refresh the outcome is
  ambiguous and the caller runs check-then-retry (M1).
- Each call gets a fresh correlation_id; one log line and one AuditEvent row per call carrying
  only correlation_id, server, tool, hashed_user, duration_ms, status and error class.
- Results: structuredContent first, else the first content block; `isError` and
  `{success:false}` raise SwiggyToolError (terminal).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

import httpx2
import mcp_types as types
import structlog
from django.conf import settings
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from core.models import AuditStatus
from core.services.audit import record as audit_record
from swiggy import calllog, oauth
from swiggy.errors import (
    SwiggyAuthExpired,
    SwiggyError,
    SwiggyReauthRequired,
    SwiggySessionRevoked,
    SwiggyToolError,
    SwiggyUpstreamError,
    classify,
)
from swiggy.hashing import hash_user_id
from swiggy.models import RevokedReason
from swiggy.registry import (
    SERVERS,
    ServerTools,
    ToolRegistry,
    ToolSpec,
    default_registry,
    validate_arguments,
)
from swiggy.retry import PER_CALL_TIMEOUT_SECONDS, RetryClass, Rng, retry_class_for, run_with_retry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence

logger = structlog.get_logger("swiggy.mcp")

# DPDP: at DEBUG the SDK logs every JSON-RPC message (tool arguments and results) and the HTTP
# stack logs request lines. Pin them to WARNING so no log level setting can emit Swiggy payloads.
PAYLOAD_LOGGERS = ("mcp", "mcp_types", "httpx2", "httpcore2", "httpx", "httpcore")
for _name in PAYLOAD_LOGGERS:
    logging.getLogger(_name).setLevel(logging.WARNING)

T = TypeVar("T")
MAX_TOOL_PAGES = 20
CLIENT_INFO = types.Implementation(name="campus-drop-api", version="0.1.0")
FAKE_ONLY_HEADERS = frozenset({"x-fake-scenario", "x-fake-retry-after"})


@dataclass
class HttpObservation:
    """Last HTTP error status seen by a transport (the SDK hides it behind a generic -32603)."""

    status: int | None = None
    retry_after: str | None = None


def _leaves(exc: BaseException) -> list[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        out: list[BaseException] = []
        for inner in exc.exceptions:
            out.extend(_leaves(inner))
        return out
    return [exc]


def map_exception(exc: BaseException, observed: HttpObservation) -> SwiggyError:
    """Translate whatever the SDK/transport raised into one domain error."""
    leaves = _leaves(exc)
    for leaf in leaves:
        if isinstance(leaf, SwiggyError):
            return leaf
    for leaf in leaves:
        if isinstance(leaf, MCPError):
            return classify(
                http_status=observed.status, rpc_code=leaf.code, retry_after=observed.retry_after
            )
    if observed.status is not None:
        return classify(
            http_status=observed.status, rpc_code=None, retry_after=observed.retry_after
        )
    timeout = any(isinstance(leaf, TimeoutError | httpx2.TimeoutException) for leaf in leaves)
    return SwiggyUpstreamError(timeout=timeout)


def _server_url(server: str) -> str:
    if server not in SERVERS:
        raise ValueError(f"unknown Swiggy MCP server {server!r}")
    return f"{oauth.mcp_base()}/{server}"


@asynccontextmanager
async def open_session(
    server: str,
    access_token: str,
    *,
    extra_headers: Mapping[str, str] | None = None,
    call_timeout: float = PER_CALL_TIMEOUT_SECONDS,
    observed: HttpObservation | None = None,
) -> AsyncIterator[tuple[Client, HttpObservation]]:
    """A fresh transport + initialized session for one server. Never reuse it after a refresh.

    Pass `observed` to read the HTTP status even when the initialize handshake itself fails
    (an expired token is rejected there, before the session ever yields).
    """
    seen: HttpObservation = observed if observed is not None else HttpObservation()

    async def on_response(response: httpx2.Response) -> None:
        if response.status_code >= 400:
            seen.status = response.status_code
            seen.retry_after = response.headers.get("retry-after")

    headers = {"Authorization": f"Bearer {access_token}"}
    if extra_headers:
        headers.update(extra_headers)
    async with (
        httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(call_timeout),
            follow_redirects=False,
            event_hooks={"response": [on_response]},
        ) as http,
        Client(
            streamable_http_client(_server_url(server), http_client=http),
            mode="legacy",  # initialize handshake, as in Swiggy's SDK guide
            cache=None,  # no SDK-level response cache: results are per user
            read_timeout_seconds=call_timeout,
            client_info=CLIENT_INFO,
        ) as client,
    ):
        yield client, seen


def _content_payload(result: types.CallToolResult) -> Any:
    if not result.content:
        return None
    first = result.content[0]
    if isinstance(first, types.TextContent):
        try:
            return json.loads(first.text)
        except ValueError:
            return first.text
    return first.model_dump(mode="json", by_alias=True, exclude_none=True)


def _payload(result: types.CallToolResult) -> Any:
    """structuredContent first, else the first content block.

    Live (2026-12-16): Dineout get_available_slots returns only a message in the text JSON and
    the slots in structuredContent. When both are JSON objects and differ, they are merged with
    structuredContent winning; if the text uses the `{success, data}` envelope, the structured
    keys are merged into `data`.
    """
    structured = result.structured_content
    text = _content_payload(result)
    if structured is None:
        return text
    if not isinstance(text, dict) or text == structured:
        return structured
    merged = dict(text)
    data = merged.get("data")
    if isinstance(data, dict):
        merged["data"] = {**data, **structured}
    else:
        merged.update(structured)
    return merged


def parse_tool_result(result: types.CallToolResult) -> Any:
    """Payload of a tool result, or SwiggyToolError for isError / success:false."""
    payload = _payload(result)
    envelope_failed = isinstance(payload, dict) and payload.get("success") is False
    if result.is_error or envelope_failed:
        error = payload.get("error") if isinstance(payload, dict) else None
        message: str | None = None
        report_id: str | None = None
        if isinstance(error, dict):
            raw_message = error.get("message")
            raw_report = error.get("reportId")
            message = raw_message if isinstance(raw_message, str) else None
            report_id = raw_report if isinstance(raw_report, str) else None
        elif isinstance(error, str):
            message = error
        elif isinstance(payload, str):
            message = payload
        raise SwiggyToolError(message, report_id)
    return payload


def _tool_spec(tool: types.Tool) -> ToolSpec:
    annotations = (
        tool.annotations.model_dump(mode="json", by_alias=True, exclude_none=True)
        if tool.annotations is not None
        else None
    )
    return ToolSpec(
        name=tool.name,
        title=tool.title,
        description=tool.description,
        input_schema=dict(tool.input_schema),
        output_schema=dict(tool.output_schema) if tool.output_schema is not None else None,
        annotations=annotations,
    )


class SwiggyMcp:
    """Per-user, per-unit-of-work facade over the four Swiggy MCP servers."""

    def __init__(
        self,
        user_id: Any,
        *,
        registry: ToolRegistry = default_registry,
        extra_headers: Mapping[str, str] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        rng: Rng | None = None,
    ) -> None:
        self.user_id = user_id
        self.hashed_user = hash_user_id(user_id)
        self.registry = registry
        headers = {k.lower(): v for k, v in (extra_headers or {}).items()}
        if settings.MCP_MODE != "fake" and set(headers) & FAKE_ONLY_HEADERS:
            raise ValueError("fake scenario headers are only allowed in MCP_MODE=fake")
        self.extra_headers = headers
        self._sleep = sleep
        self._clock = clock
        self._rng = rng
        self._grant: oauth.AccessGrant | None = None

    # ------------------------------------------------------------------ tokens
    async def grant(self) -> oauth.AccessGrant:
        if self._grant is None:
            self._grant = await oauth.run_sync(oauth.access_token_for, self.user_id)
        return self._grant

    async def _refresh_after_401(self, grant: oauth.AccessGrant) -> oauth.AccessGrant:
        token = await oauth.run_sync(
            oauth.refresh_connection, grant.connection_id, stale_access_token=grant.access_token
        )
        self._grant = oauth.AccessGrant(grant.connection_id, token)
        return self._grant

    # ------------------------------------------------------------------ core call path
    async def _once(self, server: str, token: str, op: Callable[[Client], Awaitable[T]]) -> T:
        observed = HttpObservation()
        try:
            async with open_session(
                server, token, extra_headers=self.extra_headers, observed=observed
            ) as (client, _):
                return await op(client)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:
            leaves = _leaves(exc)
            if any(isinstance(leaf, KeyboardInterrupt | SystemExit) for leaf in leaves):
                raise
            if any(isinstance(leaf, asyncio.CancelledError) for leaf in leaves):
                raise asyncio.CancelledError from exc  # let asyncio.timeout see the cancel
            raise map_exception(exc, observed) from None

    async def _authed(
        self,
        server: str,
        op: Callable[[Client], Awaitable[T]],
        retry_class: RetryClass,
    ) -> T:
        """One logical attempt: refresh once on 401 and rebuild the transport."""
        grant = await self.grant()
        try:
            return await self._once(server, grant.access_token, op)
        except SwiggySessionRevoked:
            await oauth.run_sync(
                oauth.revoke_connection, grant.connection_id, RevokedReason.SESSION_REVOKED
            )
            raise
        except SwiggyAuthExpired:
            grant = await self._refresh_after_401(grant)
        if retry_class == "never":
            # The token is fresh now, but the first send may have reached Swiggy: ambiguous.
            raise SwiggyUpstreamError()
        try:
            return await self._once(server, grant.access_token, op)
        except SwiggyReauthRequired:
            await oauth.run_sync(
                oauth.revoke_connection, grant.connection_id, RevokedReason.SESSION_REVOKED
            )
            raise SwiggyReauthRequired() from None

    async def _run(
        self,
        *,
        event: str,
        server: str,
        tool: str,
        retry_class: RetryClass,
        op: Callable[[Client], Awaitable[T]],
    ) -> T:
        correlation_id = uuid.uuid4()
        start = time.monotonic()
        attempts = 0

        async def attempt() -> T:
            nonlocal attempts
            attempts += 1
            return await self._authed(server, op, retry_class)

        kwargs: dict[str, Any] = {"retry_class": retry_class, "clock": self._clock}
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        if self._rng is not None:
            kwargs["rng"] = self._rng
        try:
            result = await run_with_retry(attempt, **kwargs)
        except SwiggyError as exc:
            await self._record(
                event=event,
                server=server,
                tool=tool,
                correlation_id=correlation_id,
                start=start,
                attempts=attempts,
                error=exc,
            )
            raise
        await self._record(
            event=event,
            server=server,
            tool=tool,
            correlation_id=correlation_id,
            start=start,
            attempts=attempts,
            error=None,
        )
        return result

    async def _record(
        self,
        *,
        event: str,
        server: str,
        tool: str,
        correlation_id: uuid.UUID,
        start: float,
        attempts: int,
        error: SwiggyError | None,
    ) -> None:
        duration_ms = int((time.monotonic() - start) * 1000)
        error_class = type(error).__name__ if error else ""
        fields: dict[str, Any] = {
            "correlation_id": str(correlation_id),
            "request_id": structlog.contextvars.get_contextvars().get("correlation_id"),
            "server": server,
            "tool": tool,
            "hashed_user": self.hashed_user,
            "duration_ms": duration_ms,
            "status": "error" if error else "ok",
            "attempts": attempts,
        }
        if settings.DEBUG:  # dev call panel only: same payload-free fields, in memory
            calllog.add(
                self.hashed_user,
                server=server,
                tool=tool,
                status=str(fields["status"]),
                duration_ms=duration_ms,
                attempts=attempts,
                error_class=error_class,
            )
        if error is not None:
            fields["error_class"] = error_class
            if isinstance(error, SwiggyToolError) and error.report_id:
                fields["report_id"] = error.report_id
            logger.warning("swiggy.mcp_call", **fields)
        else:
            logger.info("swiggy.mcp_call", **fields)
        try:
            await oauth.run_sync(
                audit_record,
                event,
                status=AuditStatus.ERROR if error else AuditStatus.OK,
                hashed_user=self.hashed_user,
                server=server,
                tool=tool[:64],
                error_class=error_class,
                duration_ms=duration_ms,
                correlation_id=str(correlation_id),
            )
        except Exception as exc:
            logger.warning("swiggy.audit_failed", error_class=type(exc).__name__)

    # ------------------------------------------------------------------ public API
    async def list_tools(self, server: str, *, refresh: bool = False) -> ServerTools:
        """tools/list for one server through the per-connection 10 min cache."""
        grant = await self.grant()

        async def fetch_all(client: Client) -> Sequence[ToolSpec]:
            specs: list[ToolSpec] = []
            cursor: str | None = None
            for _ in range(MAX_TOOL_PAGES):
                page = await client.list_tools(cursor=cursor)
                specs.extend(_tool_spec(tool) for tool in page.tools)
                cursor = page.next_cursor
                if not cursor:
                    break
            return specs

        async def fetch() -> Sequence[ToolSpec]:
            return await self._run(
                event="mcp.tools_list",
                server=server,
                tool="tools/list",
                retry_class="safe",
                op=fetch_all,
            )

        return await self.registry.get(grant.connection_id, server, fetch, refresh=refresh)

    async def call_tool(
        self,
        server: str,
        tool: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        retry_class: RetryClass | None = None,
    ) -> Any:
        """Validate against the cached schema, call, and return the parsed payload."""
        args = dict(arguments or {})
        listing = await self.list_tools(server)
        validate_arguments(listing.require(tool), args)

        async def op(client: Client) -> Any:
            return parse_tool_result(await client.call_tool(tool, args))

        try:
            return await self._run(
                event="mcp.call",
                server=server,
                tool=tool,
                retry_class=retry_class or retry_class_for(tool),
                op=op,
            )
        except SwiggyToolError as exc:
            logger.warning(
                "swiggy.tool_error",
                server=server,
                tool=tool,
                hashed_user=self.hashed_user,
                report_id=exc.report_id,
                status="error",
            )
            raise
