"""Swiggy use cases for the API layer (no HTTP code). Async; blocking work runs via oauth.run_sync.

`revoke_for_user` is the hook core calls on DELETE /me (core/services/swiggy_bridge.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import structlog
from django.conf import settings

from core.errors import PROBLEM_TYPE_PREFIX
from swiggy import oauth
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyError, SwiggyReauthRequired
from swiggy.models import RevokedReason, SwiggyConnection
from swiggy.registry import SERVERS, ToolRegistry, default_registry

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

logger = structlog.get_logger("swiggy.services")


# ---------------------------------------------------------------------------------- redirects
def frontend_url(path: str, **query: str) -> str:
    """Absolute URL on FRONTEND_ORIGIN. `path` is always one of our fixed, relative paths."""
    origin = str(settings.FRONTEND_ORIGIN).rstrip("/")
    return f"{origin}{path}?{urlencode(query)}" if query else f"{origin}{path}"


def failure_redirect(reason: oauth.CallbackReason) -> str:
    if reason is oauth.CallbackReason.NOT_SIGNED_IN:
        return frontend_url("/signin", swiggy="error", reason=reason.value)
    return frontend_url("/profile", swiggy="error", reason=reason.value)


# ---------------------------------------------------------------------------------- connect
async def start_connect(user: Any, return_to: str | None) -> tuple[str, datetime]:
    return await oauth.run_sync(oauth.start_authorization, user, return_to)


async def complete_callback(
    user: Any, *, code: str | None, state: str | None, error: str | None
) -> str:
    """Always returns a redirect URL on FRONTEND_ORIGIN (success or a fixed failure reason)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return failure_redirect(oauth.CallbackReason.NOT_SIGNED_IN)
    try:
        return_to = await oauth.run_sync(
            oauth.complete_authorization, user, code=code, state=state, error=error
        )
    except oauth.CallbackError as exc:
        return failure_redirect(exc.reason)
    except SwiggyError:  # discovery failed while exchanging
        return failure_redirect(oauth.CallbackReason.UPSTREAM_UNAVAILABLE)
    # return_to was validated against RETURN_TO_RE when stored; re-check defensively.
    try:
        safe = oauth.valid_return_to(return_to)
    except ValueError:
        safe = oauth.DEFAULT_RETURN_TO
    return frontend_url(safe, swiggy="connected")


# ---------------------------------------------------------------------------------- status
@dataclass(frozen=True)
class ConnectionStatusView:
    connected: bool
    connected_at: datetime | None = None
    expires_at: datetime | None = None
    scope: str | None = None


def _status(user: Any) -> ConnectionStatusView:
    conn = SwiggyConnection.objects.filter(user=user).first()
    if conn is None or not conn.is_active:
        return ConnectionStatusView(connected=False)
    return ConnectionStatusView(
        connected=True,
        connected_at=conn.connected_at,
        expires_at=conn.expires_at,
        scope=conn.scope or None,
    )


async def connection_status(user: Any) -> ConnectionStatusView:
    return await oauth.run_sync(_status, user)


# ---------------------------------------------------------------------------------- disconnect
async def disconnect(user: Any) -> bool:
    """User-initiated disconnect. Returns upstream_revoked."""
    return await oauth.run_sync(oauth.disconnect, user, RevokedReason.USER_DISCONNECT)


async def revoke_for_user(user: Any) -> None:
    """DELETE /me hook: best-effort upstream logout, then wipe tokens (reason account_deleted)."""
    await oauth.run_sync(oauth.disconnect, user, RevokedReason.ACCOUNT_DELETED)


# ---------------------------------------------------------------------------------- dev tools
@dataclass
class DevServerTools:
    server: str
    status: str
    cached: bool = False
    fetched_at: datetime | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, str] | None = None

    @property
    def tool_count(self) -> int:
        return len(self.tools)


async def dev_tools(
    user: Any,
    *,
    server: str | None = None,
    refresh: bool = False,
    registry: ToolRegistry = default_registry,
    extra_headers: Mapping[str, str] | None = None,
) -> list[DevServerTools]:
    """tools/list for one or all servers, sequentially (live guidance: initialise domains one at
    a time). A failing server reports status "error"; a reauth failure fails the whole call."""
    mcp = SwiggyMcp(user.pk, registry=registry, extra_headers=extra_headers)
    await mcp.grant()  # SwiggyNotConnected / SwiggyReauthRequired before any upstream call
    results: list[DevServerTools] = []
    for name in (server,) if server else SERVERS:
        try:
            listing = await mcp.list_tools(name, refresh=refresh)
        except SwiggyReauthRequired:
            raise
        except SwiggyError as exc:
            results.append(
                DevServerTools(
                    server=name,
                    status="error",
                    error={"type": f"{PROBLEM_TYPE_PREFIX}{exc.slug}", "title": exc.title},
                )
            )
            continue
        results.append(
            DevServerTools(
                server=name,
                status="ok",
                cached=listing.cached,
                fetched_at=listing.fetched_at,
                tools=[
                    {
                        "name": spec.name,
                        "title": spec.title,
                        "description": spec.description,
                        "input_schema": dict(spec.input_schema),
                        "output_schema": dict(spec.output_schema) if spec.output_schema else None,
                        "annotations": dict(spec.annotations) if spec.annotations else None,
                    }
                    for spec in sorted(listing.tools.values(), key=lambda s: s.name)
                ],
            )
        )
    return results
