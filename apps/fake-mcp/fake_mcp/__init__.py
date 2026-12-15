"""Fake Swiggy MCP server for tests and local dev (MCP_MODE=fake).

Mirrors the live layout: four Streamable HTTP MCP mounts (/food /im /dineout /scenes) and the
OAuth endpoints (/.well-known/*, /auth/register|authorize|token|logout). Tool names and input
schemas come from fixtures/tools_<server>.json. All data is fictional.
"""

SERVERS: tuple[str, ...] = ("food", "im", "dineout", "scenes")
