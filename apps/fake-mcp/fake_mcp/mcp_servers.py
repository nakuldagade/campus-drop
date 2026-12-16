"""The four fake MCP servers (/food /im /dineout /scenes) over stateless Streamable HTTP.

Each mount is a low-level `mcp.server.Server` whose tools/list comes verbatim from the fixture
(so names and input schemas mirror live), wrapped in an ASGI gate that:
- requires a valid Bearer access token issued by the fake OAuth server (401 otherwise);
- applies the X-Fake-Scenario header, or a scenario armed in FakeState, to tools/* requests.

tools/call validates arguments against the fixture schema, then runs the stateful per-user
behaviour in fake_mcp.domain (Food, Dineout, Scenes). Tools without fake behaviour (Instamart,
widget-only tools) return a fictional placeholder.

X-Fake-Scenario may carry several comma-separated names. HTTP and JSON-RPC scenarios short-circuit
in the gate. For placement tools, `place_timeout_not_created` answers 504 without reaching the tool
and `place_timeout_created` / `book_timeout_no_order_id` run the tool (the order exists) and then
answer 504. `place_lookup_fails` answers 500 for get_food_orders only.
"""

from __future__ import annotations

import json
from typing import Any

import jsonschema
import mcp_types as types
from mcp.server import Server
from mcp.server.context import ServerRequestContext
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fake_mcp.domain import (
    HTTP_500_FOR,
    STRUCTURED_KEY,
    TIMEOUT_CREATED,
    TIMEOUT_NOT_CREATED,
    CallContext,
    ToolFailureError,
    dispatch,
)
from fake_mcp.fixtures import load_tools, tool_by_name
from fake_mcp.state import FakeState

SCENARIO_HEADER = b"x-fake-scenario"
RETRY_AFTER_HEADER = b"x-fake-retry-after"
TOOLS_METHODS = frozenset({"tools/list", "tools/call"})

_HTTP_SCENARIOS: dict[str, tuple[int, dict[str, Any]]] = {
    "token_expired": (401, {"error": "invalid_token", "error_description": "Token expired"}),
    "session_revoked": (419, {"error": "session_revoked"}),
    "forbidden": (403, {"error": "insufficient_scope"}),
    "rate_limited": (429, {"error": "rate_limited"}),
    "server_error": (500, {"error": "server_error"}),
    "bad_request": (400, {"success": False, "error": {"message": "Invalid addressId"}}),
}
_RPC_SCENARIOS: dict[str, tuple[int, str]] = {
    "rpc_unauthenticated": (-32001, "Unauthenticated"),
    "rpc_forbidden": (-32003, "Forbidden"),
    "rpc_rate_limited": (-32000, "Too many requests"),
    "rpc_internal": (-32603, "Internal error"),
}


def _text_result(
    payload: dict[str, Any],
    *,
    is_error: bool = False,
    structured: dict[str, Any] | None = None,
) -> types.CallToolResult:
    """Text JSON plus structuredContent (the same object unless the tool splits them)."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload))],
        structured_content=structured if structured is not None else payload,
        is_error=is_error,
    )


def _scope_value(ctx: ServerRequestContext[Any, Any], key: str) -> Any:
    scope = getattr(ctx.request, "scope", None)
    return scope.get(key) if isinstance(scope, dict) else None


def _scope_scenarios(ctx: ServerRequestContext[Any, Any]) -> frozenset[str]:
    value = _scope_value(ctx, "fake_scenarios")
    return value if isinstance(value, frozenset) else frozenset()


def build_server(server: str, state: FakeState) -> Server[Any]:
    async def list_tools(
        ctx: ServerRequestContext[Any, Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        tools = list(load_tools(server))
        size = state.tools_page_size
        if not size:
            return types.ListToolsResult(tools=tools)
        start = int(params.cursor) if params and params.cursor else 0
        end = start + size
        next_cursor = str(end) if end < len(tools) else None
        return types.ListToolsResult(tools=tools[start:end], next_cursor=next_cursor)

    async def call_tool(  # noqa: PLR0911 - one return per outcome kind
        ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        scenarios = _scope_scenarios(ctx)
        tool = tool_by_name(server, params.name)
        if tool is None:
            return _text_result(
                {"success": False, "error": {"message": f"Unknown tool {params.name}"}},
                is_error=True,
            )
        args = params.arguments or {}
        errors = sorted(
            jsonschema.Draft202012Validator(tool.input_schema).iter_errors(args),
            key=lambda e: list(e.path),
        )
        if errors:
            where = ".".join(str(p) for p in errors[0].path) or "arguments"
            return _text_result(
                {"success": False, "error": {"message": f"Invalid {where}"}}, is_error=True
            )
        if "tool_error" in scenarios:
            return _text_result(
                {"success": False, "error": {"message": "Restaurant is closed right now"}},
                is_error=True,
            )
        if "success_false" in scenarios:
            return _text_result(
                {
                    "success": False,
                    "error": {
                        "message": "Minimum order value not met",
                        "reportId": "FAKE-REPORT-0001",
                        "reportHint": "Share this id with Swiggy support",
                    },
                }
            )
        user = _scope_value(ctx, "fake_user")
        if isinstance(user, str):
            with state.lock:
                call = CallContext(
                    server=server,
                    world=state.world(user),
                    scenarios=scenarios,
                    now=state.clock(),
                    polls_to_success=state.polls_to_success,
                    track_step_seconds=state.track_step_seconds,
                    public_base=state.public_base,
                )
                try:
                    data = dispatch(params.name, dict(args), call)
                except ToolFailureError as failure:
                    error: dict[str, Any] = {"message": failure.message}
                    if failure.report_id:
                        error["reportId"] = failure.report_id
                    return _text_result({"success": False, "error": error}, is_error=True)
            if data is not None:
                structured = data.pop(STRUCTURED_KEY, None)
                return _text_result({"success": True, "data": data}, structured=structured)
        return _text_result(
            {"success": True, "data": {"fixture": True, "tool": params.name, "server": server}}
        )

    return Server(
        f"fake-swiggy-{server}",
        version="0.0.0-fake",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


class McpGate:
    """ASGI wrapper: bearer auth plus scenario injection in front of one MCP mount."""

    def __init__(self, app: ASGIApp, state: FakeState, server: str) -> None:
        self.app = app
        self.state = state
        self.server = server

    async def __call__(  # noqa: PLR0911 - one early return per gate outcome
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"").decode("latin-1")
        token = auth[7:] if auth.lower().startswith("bearer ") else ""
        if not token or not self.state.access_ok(token):
            await _send_json(
                send,
                401,
                {"error": "invalid_token"},
                extra=[(b"www-authenticate", b'Bearer error="invalid_token"')],
            )
            return

        body = await _read_body(receive)
        method, request_id, tool_name = _rpc_method(body)
        if method in TOOLS_METHODS:
            self.state.bump(f"{self.server}:{method}")
            header = headers.get(SCENARIO_HEADER, b"").decode("latin-1")
            names = {n.strip() for n in header.split(",") if n.strip()}
            user = self.state.user_for(token)
            armed = None if header else self.state.take("mcp", tool_name, user=user)
            if armed:
                names.add(armed.name)
            retry_after = headers.get(RETRY_AFTER_HEADER, b"").decode("latin-1") or (
                (armed.retry_after if armed else None) or "30"
            )
            for scenario in sorted(names):
                if scenario in _HTTP_SCENARIOS:
                    status, payload = _HTTP_SCENARIOS[scenario]
                    extra = [(b"retry-after", retry_after.encode())] if status == 429 else []
                    await _send_json(send, status, payload, extra=extra)
                    return
                if scenario in _RPC_SCENARIOS:
                    code, message = _RPC_SCENARIOS[scenario]
                    await _send_json(
                        send,
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "error": {"code": code, "message": message},
                        },
                    )
                    return
            call = tool_name if method == "tools/call" else None

            def hits(table: dict[str, frozenset[str]]) -> bool:
                return any(name in table and call in table[name] for name in names)

            if hits(HTTP_500_FOR):
                await _send_json(send, 500, {"error": "server_error"})
                return
            if hits(TIMEOUT_NOT_CREATED):
                await _send_json(send, 504, {"error": "gateway_timeout"})
                return
            scope = {**scope, "fake_scenarios": frozenset(names), "fake_user": user}
            if hits(TIMEOUT_CREATED):
                await self.app(scope, _replay(body), _discard)
                await _send_json(send, 504, {"error": "gateway_timeout"})
                return

        await self.app(scope, _replay(body), send)


async def _discard(message: Message) -> None:
    """Swallow the real response: the tool ran, but the caller never hears back."""


async def _read_body(receive: Receive) -> bytes:
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] != "http.request":
            break
        chunks.append(message.get("body", b""))
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def _replay(body: bytes) -> Receive:
    sent = False

    async def receive() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    return receive


def _rpc_method(body: bytes) -> tuple[str | None, Any, str | None]:
    """(method, id, tools/call name) of a single JSON-RPC request body."""
    try:
        data = json.loads(body) if body else None
    except ValueError:
        return None, None, None
    if isinstance(data, dict):
        method = data.get("method")
        params = data.get("params")
        name = params.get("name") if isinstance(params, dict) else None
        return (
            (method if isinstance(method, str) else None),
            data.get("id"),
            (name if isinstance(name, str) else None),
        )
    return None, None, None


async def _send_json(
    send: Send,
    status: int,
    payload: dict[str, Any],
    *,
    extra: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(payload).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        *(extra or []),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def build_session_manager(server: str, state: FakeState) -> StreamableHTTPSessionManager:
    return StreamableHTTPSessionManager(
        app=build_server(server, state), json_response=True, stateless=True
    )
