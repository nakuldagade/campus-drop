"""ASGI app factory for the fake Swiggy MCP server."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route

from fake_mcp import SERVERS
from fake_mcp.control import routes as control_routes
from fake_mcp.mcp_servers import McpGate, build_session_manager
from fake_mcp.oauth import routes as oauth_routes
from fake_mcp.pay_page import routes as pay_routes
from fake_mcp.state import FakeState


async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def create_app(state: FakeState | None = None) -> Starlette:
    fake = state or FakeState()
    managers = {server: build_session_manager(server, fake) for server in SERVERS}

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for manager in managers.values():
                await stack.enter_async_context(manager.run())
            yield

    routes: list[BaseRoute] = [
        Route("/healthz", healthz),
        *control_routes,
        *pay_routes,
        *oauth_routes,
    ]
    for server, manager in managers.items():
        gate = McpGate(StreamableHTTPASGIApp(manager), fake, server)
        routes.append(Route(f"/{server}", endpoint=gate))
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.fake = fake
    return app
