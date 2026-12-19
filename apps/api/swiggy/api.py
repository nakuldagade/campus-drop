"""Swiggy routers (docs/api-contract-m0.md §3, endpoints 9-13). Thin: logic is in swiggy.services.

Mount both at "/" on the NinjaAPI:
- `router`: swiggy/connect, swiggy/status, swiggy/disconnect, and dev/swiggy/tools only when
  DEBUG is true at import time (otherwise 404 and absent from OpenAPI).
- `callback_router`: auth/swiggy/callback (browser navigation; always a 302 to FRONTEND_ORIGIN).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils import timezone
from ninja import Router
from ninja.params import functions as params

from core import ratelimit
from core.auth import SessionAuth
from core.errors import NotFound, RateLimited, ValidationProblem
from core.schemas import ProblemOut
from swiggy import calllog, oauth, services
from swiggy.hashing import hash_user_id
from swiggy.schemas import (
    ConnectOut,
    DevCallOut,
    DevCallsOut,
    DevServerError,
    DevServerOut,
    DevToolOut,
    DevToolsOut,
    DisconnectOut,
    ServerName,
    StatusOut,
)

if TYPE_CHECKING:
    from core.models import User

auth = SessionAuth()
RETURN_TO_PATTERN = oauth.RETURN_TO_RE.pattern
P401 = {401: ProblemOut}
P429 = {429: ProblemOut}


def _user(request: HttpRequest) -> User:
    return cast("User", request.auth)  # type: ignore[attr-defined]


def build_router(*, include_dev: bool) -> Router:
    router = Router(tags=["swiggy"])

    @router.get(
        "/swiggy/connect",
        auth=auth,
        response={200: ConnectOut, **P401, 422: ProblemOut, **P429, 502: ProblemOut},
        summary="Start Swiggy OAuth (DCR + PKCE); returns the authorize URL",
        operation_id="swiggy_connect",
    )
    async def swiggy_connect(
        request: HttpRequest,
        return_to: str | None = params.Query(None, max_length=201, pattern=RETURN_TO_PATTERN),
    ) -> ConnectOut:
        await ratelimit.enforce(request, "swiggy-connect", "10/m", per="user")
        try:
            url, expires_at = await services.start_connect(_user(request), return_to)
        except ValueError:
            raise ValidationProblem(
                errors=[
                    {"loc": ["query", "return_to"], "msg": "Invalid path", "type": "value_error"}
                ]
            ) from None
        return ConnectOut(authorize_url=url, expires_at=expires_at)

    @router.get(
        "/swiggy/status",
        auth=auth,
        response={200: StatusOut, **P401, **P429},
        summary="Swiggy connection status (no upstream call, never tokens)",
        operation_id="swiggy_status",
    )
    async def swiggy_status(request: HttpRequest) -> StatusOut:
        await ratelimit.enforce(request, "swiggy-status", "60/m", per="user")
        view = await services.connection_status(_user(request))
        return StatusOut(
            connected=view.connected,
            connected_at=view.connected_at,
            expires_at=view.expires_at,
            scope=view.scope,
        )

    @router.post(
        "/swiggy/disconnect",
        auth=auth,
        response={200: DisconnectOut, **P401, **P429},
        summary="Disconnect Swiggy: upstream logout, then wipe tokens",
        operation_id="swiggy_disconnect",
    )
    async def swiggy_disconnect(request: HttpRequest) -> DisconnectOut:
        await ratelimit.enforce(request, "swiggy-disconnect", "10/m", per="user")
        upstream = await services.disconnect(_user(request))
        return DisconnectOut(upstream_revoked=upstream)

    if include_dev:

        @router.get(
            "/dev/swiggy/calls",
            auth=auth,
            response={200: DevCallsOut, **P401, **P429},
            summary="DEV ONLY: this user's recent Swiggy MCP calls (payload-free)",
            operation_id="dev_swiggy_calls",
        )
        async def dev_swiggy_calls(request: HttpRequest, since: int = 0) -> DevCallsOut:
            if not settings.DEBUG:
                raise NotFound()
            await ratelimit.enforce(request, "swiggy-dev-calls", "120/m", per="user")
            rows, latest = calllog.since(hash_user_id(_user(request).pk), max(since, 0))
            return DevCallsOut(
                mode="live" if settings.MCP_MODE == "live" else "fake",
                calls=[
                    DevCallOut(
                        seq=c.seq,
                        at=c.at,
                        server=cast("Any", c.server),
                        tool=c.tool,
                        status="error" if c.status == "error" else "ok",
                        duration_ms=c.duration_ms,
                        attempts=c.attempts,
                        error_class=c.error_class or None,
                    )
                    for c in rows
                ],
                last_seq=latest,
            )

        @router.get(
            "/dev/swiggy/tools",
            auth=auth,
            response={200: DevToolsOut, **P401, 409: ProblemOut, **P429},
            summary="DEV ONLY: live tools/list per Swiggy server",
            operation_id="dev_swiggy_tools",
        )
        async def dev_swiggy_tools(
            request: HttpRequest, server: ServerName | None = None, refresh: bool = False
        ) -> DevToolsOut:
            if not settings.DEBUG:
                raise NotFound()
            await ratelimit.enforce(request, "swiggy-dev-tools", "10/m", per="user")
            if refresh:
                await ratelimit.enforce(request, "swiggy-dev-tools-refresh", "6/m", per="user")
            rows = await services.dev_tools(_user(request), server=server, refresh=refresh)
            return DevToolsOut(
                mode="live" if settings.MCP_MODE == "live" else "fake",
                generated_at=timezone.now(),
                servers=[
                    DevServerOut(
                        server=cast("Any", row.server),
                        status="ok" if row.status == "ok" else "error",
                        cached=row.cached,
                        fetched_at=row.fetched_at,
                        tool_count=row.tool_count,
                        tools=[DevToolOut(**tool) for tool in row.tools],
                        error=DevServerError(**row.error) if row.error else None,
                    )
                    for row in rows
                ],
            )

    return router


router = build_router(include_dev=bool(settings.DEBUG))

callback_router = Router(tags=["swiggy"])


@callback_router.get(
    "/auth/swiggy/callback",
    response={302: None},
    summary="Swiggy OAuth redirect target; always 302 to the frontend",
    operation_id="swiggy_oauth_callback",
)
async def swiggy_oauth_callback(
    request: HttpRequest,
    code: str | None = params.Query(None, max_length=2048),
    state: str | None = params.Query(None, max_length=512),
    error: str | None = params.Query(None, max_length=256),
    error_description: str | None = params.Query(None, max_length=2048),  # noqa: ARG001 - never used
) -> HttpResponse:
    try:
        await ratelimit.enforce(request, "swiggy-callback", "20/m", per="ip")
    except RateLimited:
        # Browser navigation: keep the "always 302" contract instead of a JSON 429.
        return HttpResponseRedirect(
            services.failure_redirect(oauth.CallbackReason.UPSTREAM_UNAVAILABLE)
        )
    user = await request.auser()
    target = await services.complete_callback(
        user if user.is_authenticated and user.is_active else None,
        code=code,
        state=state,
        error=error,
    )
    return HttpResponseRedirect(target)
