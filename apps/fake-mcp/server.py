"""Fake Swiggy MCP server on :8765 (MCP_MODE=fake). Run: `uv run python server.py`.

Mounts /food /im /dineout /scenes (Streamable HTTP, stateless) plus the fake OAuth endpoints.
Fixtures are fictional. Food/Dineout/Scenes input schemas are live (2026-12-16); see each
tool's `_provenance`. Control: /_fake/arm, /_fake/reset, /_fake/pay/{paasId}.
"""

import os

import uvicorn

from fake_mcp.app import create_app

PORT = 8765

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=PORT)
