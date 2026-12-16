"""Test-only control endpoints (fake mode): arm scenarios and reset state.

POST /_fake/arm {"scenario": "upi_failed", "count": 1, "tool": "check_payment_status",
                 "user": "fake-user-1", "target": "mcp", "retry_after": "2"}
POST /_fake/reset
POST /_fake/scenario is the M0 name for /_fake/arm ("times" is accepted for "count").
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from fake_mcp.state import FakeState


def _opt(body: dict[str, object], key: str) -> str | None:
    value = body.get(key)
    return str(value) if value else None


async def arm(request: Request) -> JSONResponse:
    state: FakeState = request.app.state.fake
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"error": "invalid_request"}, status_code=400)
    try:
        count = int(str(body.get("count", body.get("times", 1))))
        state.arm(
            str(body.get("target", "mcp")),
            str(body.get("scenario", "")),
            times=count,
            retry_after=_opt(body, "retry_after"),
            tool=_opt(body, "tool"),
            user=_opt(body, "user"),
        )
    except (TypeError, ValueError):
        return JSONResponse({"error": "unknown_scenario"}, status_code=400)
    return JSONResponse({"armed": True})


async def reset(request: Request) -> JSONResponse:
    state: FakeState = request.app.state.fake
    state.reset()
    return JSONResponse({"reset": True})


routes = [
    Route("/_fake/arm", arm, methods=["POST"]),
    Route("/_fake/scenario", arm, methods=["POST"]),
    Route("/_fake/reset", reset, methods=["POST"]),
]
