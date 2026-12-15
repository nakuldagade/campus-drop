"""The four fake MCP servers (/food /im /dineout /scenes) over stateless Streamable HTTP.

Each mount is a low-level `mcp.server.Server` whose tools/list comes verbatim from the fixture
(so names and input schemas mirror live), wrapped in an ASGI gate that:
- requires a valid Bearer access token issued by the fake OAuth server (401 otherwise);
- applies the X-Fake-Scenario header, or a scenario armed in FakeState, to tools/* requests.

M0 needs tools/list only. tools/call validates arguments against the fixture schema and returns a
fictional placeholder; per-tool behaviour arrives in M1.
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


def _text_result(payload: dict[str, Any], *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload))],
        structured_content=payload,
        is_error=is_error,
    )


def _scope_scenario(ctx: ServerRequestContext[Any, Any]) -> str | None:
    request = ctx.request
    scope = getattr(request, "scope", None)
    if isinstance(scope, dict):
        value = scope.get("fake_scenario")
        return value if isinstance(value, str) else None
    return None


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

    async def call_tool(
        ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        scenario = _scope_scenario(ctx)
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
        if scenario == "tool_error":
            return _text_result(
                {"success": False, "error": {"message": "Restaurant is closed right now"}},
                is_error=True,
            )
        if scenario == "success_false":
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

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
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
        method, request_id = _rpc_method(body)
        if method in TOOLS_METHODS:
            self.state.bump(f"{self.server}:{method}")
            header = headers.get(SCENARIO_HEADER, b"").decode("latin-1")
            armed = None if header else self.state.take("mcp")
            scenario = header or (armed.name if armed else "")
            retry_after = headers.get(RETRY_AFTER_HEADER, b"").decode("latin-1") or (
                (armed.retry_after if armed else None) or "30"
            )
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
            if scenario:
                scope = {**scope, "fake_scenario": scenario}

        await self.app(scope, _replay(body), send)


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


def _rpc_method(body: bytes) -> tuple[str | None, Any]:
    try:
        data = json.loads(body) if body else None
    except ValueError:
        return None, None
    if isinstance(data, dict):
        method = data.get("method")
        return (method if isinstance(method, str) else None), data.get("id")
    return None, None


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
