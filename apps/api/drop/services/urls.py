"""Allowlist for Swiggy-provided URLs handed to the browser (bridge_url, track_url)."""

from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings


def allowed_url(url: str | None) -> str | None:  # noqa: PLR0911
    """https on *.swiggy.com; in fake mode also the fake server's own origin. Otherwise None."""
    if not url or len(url) > 500:
        return None
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.username or parts.password:
        return None
    if parts.scheme == "https" and host.endswith(".swiggy.com"):
        return url
    if settings.MCP_MODE == "fake":
        base = urlsplit(settings.SWIGGY_MCP_BASE)
        if (parts.scheme, parts.netloc) == (base.scheme, base.netloc):
            return url
        if host == "fake-mcp.invalid":
            return url
    return None
