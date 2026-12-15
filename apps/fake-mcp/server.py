"""Fake Swiggy MCP server skeleton on :8765.

The mcp-integration-engineer adds the four FastMCP mounts (/food /im /dineout /scenes), the fake
OAuth endpoints and fixtures. This skeleton only serves /healthz so compose can health-check it.
"""

import os

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

PORT = 8765


async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


app = Starlette(routes=[Route("/healthz", healthz)])

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=PORT)
