"""Readiness checks: DB and MCP base reachability. No tool calls, no hostnames in output."""

from __future__ import annotations

import asyncio
import contextlib
import ssl
from urllib.parse import urlparse

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import connection

CHECK_TIMEOUT = 2.0


def _db_ping() -> bool:
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
            return bool(cur.fetchone() == (1,))
    except Exception:
        return False


async def check_database() -> bool:
    try:
        return await asyncio.wait_for(sync_to_async(_db_ping)(), CHECK_TIMEOUT)
    except Exception:
        return False


async def check_mcp_base() -> bool:
    """DNS plus TCP (and TLS for https) connect to the SWIGGY_MCP_BASE host."""
    parsed = urlparse(settings.SWIGGY_MCP_BASE)
    host = parsed.hostname
    if not host:
        return False
    tls = parsed.scheme == "https"
    port = parsed.port or (443 if tls else 80)
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl.create_default_context() if tls else None),
            CHECK_TIMEOUT,
        )
    except Exception:
        return False
    writer.close()
    with contextlib.suppress(Exception):  # closing errors do not change reachability
        await asyncio.wait_for(writer.wait_closed(), CHECK_TIMEOUT)
    return True
