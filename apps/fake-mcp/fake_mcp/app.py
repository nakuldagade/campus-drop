"""ASGI app factory for the fake Swiggy MCP server."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from fake_mcp import SERVERS
from fake_mcp.mcp_servers import McpGate, build_session_manager
from fake_mcp.oauth import routes as oauth_routes
from fake_mcp.state import FakeState


async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


async def arm_scenario(request: Request) -> Response:
    """Dev/e2e helper: POST {"target": "mcp", "scenario": "rate_limited", "times": 1}.

    Optional "tool" limits an mcp scenario to tools/call of that tool (e.g. place_food_order)."""
    state: FakeState = request.app.state.fake
    body = await request.json()
    try:
        state.arm(
            str(body.get("target", "mcp")),
            str(body.get("scenario", "")),
            times=int(body.get("times", 1)),
            retry_after=body.get("retry_after"),
            tool=str(body["tool"]) if body.get("tool") else None,
        )
    except ValueError:
        return JSONResponse({"error": "unknown_scenario"}, status_code=400)
    return JSONResponse({"armed": True})


async def reset(request: Request) -> JSONResponse:
    state: FakeState = request.app.state.fake
    state.reset()
    return JSONResponse({"reset": True})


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
        Route("/_fake/scenario", arm_scenario, methods=["POST"]),
        Route("/_fake/reset", reset, methods=["POST"]),
        *oauth_routes,
    ]
    for server, manager in managers.items():
        gate = McpGate(StreamableHTTPASGIApp(manager), fake, server)
        routes.append(Route(f"/{server}", endpoint=gate))
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.fake = fake
    return app
