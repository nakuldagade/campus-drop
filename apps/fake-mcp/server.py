"""Fake Swiggy MCP server on :8765 (MCP_MODE=fake). Run: `uv run python server.py`.

Mounts /food /im /dineout /scenes (Streamable HTTP, stateless) plus the fake OAuth endpoints.
Fixtures are fictional; tool schemas are PROVISIONAL (see fixtures/*.json `_provenance`).
"""

import os

import uvicorn

from fake_mcp.app import create_app

PORT = 8765

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=PORT)
