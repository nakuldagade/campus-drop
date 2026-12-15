"""Correlation-ID and security-header middleware (async-capable)."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.middleware.csrf import CsrfViewMiddleware

REQUEST_ID_HEADER = "X-Request-ID"
_RID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
logger = structlog.get_logger("core.request")

GetResponse = Callable[[HttpRequest], HttpResponse | Awaitable[HttpResponse]]


def resolve_request_id(incoming: str | None) -> str:
    if incoming and _RID_RE.match(incoming):
        return incoming
    return str(uuid.uuid4())


class _AsyncCapable:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response
        self._is_async = iscoroutinefunction(get_response)
        if self._is_async:
            markcoroutinefunction(self)

    def __call__(self, request: HttpRequest) -> Any:
        if self._is_async:
            return self._acall(request)
        return self._call(request)

    def _call(self, request: HttpRequest) -> HttpResponse:  # pragma: no cover - overridden
        raise NotImplementedError

    async def _acall(self, request: HttpRequest) -> HttpResponse:  # pragma: no cover
        raise NotImplementedError


class CorrelationIdMiddleware(_AsyncCapable):
    """Reads or generates X-Request-ID, binds it to structlog, echoes it, logs one line."""

    def _begin(self, request: HttpRequest) -> tuple[str, float]:
        rid = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.correlation_id = rid  # type: ignore[attr-defined]
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(correlation_id=rid)
        return rid, time.monotonic()

    def _finish(self, request: HttpRequest, response: HttpResponse, rid: str, t0: float) -> None:
        response[REQUEST_ID_HEADER] = rid
        logger.info(
            "request",
            method=request.method,
            path=request.path,
            status=response.status_code,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
        structlog.contextvars.clear_contextvars()

    def _call(self, request: HttpRequest) -> HttpResponse:
        rid, t0 = self._begin(request)
        response: HttpResponse = self.get_response(request)  # type: ignore[assignment]
        self._finish(request, response, rid, t0)
        return response

    async def _acall(self, request: HttpRequest) -> HttpResponse:
        rid, t0 = self._begin(request)
        response: HttpResponse = await self.get_response(request)  # type: ignore[misc]
        self._finish(request, response, rid, t0)
        return response


class SecurityHeadersMiddleware(_AsyncCapable):
    """Adds API-only hardening headers. Django's SecurityMiddleware covers nosniff, HSTS etc."""

    API_PREFIX = "/api/"
    DOCS_PREFIX = "/api/v1/docs"

    def _decorate(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.path.startswith(self.API_PREFIX):
            response["Cache-Control"] = "no-store"
            if not request.path.startswith(self.DOCS_PREFIX):
                response.setdefault(
                    "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
                )
        return response

    def _call(self, request: HttpRequest) -> HttpResponse:
        return self._decorate(request, self.get_response(request))  # type: ignore[arg-type]

    async def _acall(self, request: HttpRequest) -> HttpResponse:
        return self._decorate(request, await self.get_response(request))  # type: ignore[misc]


def _plain_view(request: HttpRequest) -> HttpResponse:  # pragma: no cover - never called
    raise NotImplementedError


class ApiCsrfViewMiddleware(CsrfViewMiddleware):
    """Django CSRF for everything, including Ninja views.

    Ninja marks its views csrf_exempt (it expects per-auth CSRF), which would leave anonymous
    POSTs such as auth/email/start unprotected. For /api/ we ignore that flag.
    """

    def process_view(
        self,
        request: HttpRequest,
        callback: Callable[..., Any],
        callback_args: tuple[Any, ...],
        callback_kwargs: dict[str, Any],
    ) -> HttpResponseForbidden | None:
        if request.path.startswith("/api/"):
            callback = _plain_view
        return super().process_view(request, callback, callback_args, callback_kwargs)
