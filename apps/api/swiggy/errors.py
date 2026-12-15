"""Swiggy domain errors and the upstream → domain mapping (ADR 0006).

Every class subclasses `core.errors.DomainError`, so the single problem+json handler in core maps
them to the HTTP statuses in docs/api-contract-m0.md. Details are fixed, user-safe copy: upstream
messages, tokens and `reportHint` never reach a response or a log line.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from core.errors import DomainError

DEFAULT_RETRY_AFTER_SECONDS = 30
MAX_RETRY_AFTER_SECONDS = 3600

# JSON-RPC codes from docs/reference/errors.md
RPC_UNAUTHENTICATED = -32001
RPC_FORBIDDEN = -32003
RPC_RATE_LIMITED = -32000  # "too many requests or method not allowed"; ADR 0006: rate limit
RPC_INTERNAL = -32603


class SwiggyError(DomainError):
    """Base for all Swiggy failures. Default maps to swiggy-upstream-error (502)."""

    slug = "swiggy-upstream-error"
    status = 502
    title = "Swiggy is unavailable"
    default_detail = "Swiggy did not respond properly. Please try again in a moment."
    retriable = False


class SwiggyNotConnected(SwiggyError):
    slug = "swiggy-not-connected"
    status = 409
    title = "Swiggy not connected"
    default_detail = "Connect your Swiggy account to continue."


class SwiggyReauthRequired(SwiggyError):
    """Refresh failed, 401 after refresh, 419, invalid_grant or vault decrypt failure."""

    slug = "swiggy-reauth-required"
    status = 409
    title = "Reconnect Swiggy"
    default_detail = "Your Swiggy session has ended. Connect Swiggy again to continue."


class SwiggyAuthExpired(SwiggyReauthRequired):
    """HTTP 401 / -32001. The client refreshes once and rebuilds the transport before giving up."""


class SwiggySessionRevoked(SwiggyReauthRequired):
    """HTTP 419: full re-authorization (phone + OTP)."""


class SwiggyScopeError(SwiggyError):
    slug = "swiggy-scope-insufficient"
    status = 409
    title = "Swiggy permissions missing"
    default_detail = "Swiggy did not grant the access we need. Connect Swiggy again."


class SwiggyRateLimited(SwiggyError):
    slug = "swiggy-rate-limited"
    status = 503
    title = "Swiggy is busy"
    default_detail = "Swiggy is receiving too many requests. Please try again shortly."
    retriable = True

    def __init__(self, retry_after: float = DEFAULT_RETRY_AFTER_SECONDS) -> None:
        self.retry_after = float(retry_after)
        super().__init__(retry_after_seconds=max(1, round(self.retry_after)))


class SwiggyUpstreamError(SwiggyError):
    """5xx, -32603, timeout or transport failure. Retriable for safe tool classes only."""

    retriable = True

    def __init__(self, detail: str | None = None, *, timeout: bool = False) -> None:
        self.timeout = timeout
        super().__init__(detail)


class SwiggyTimeout(SwiggyUpstreamError):
    slug = "swiggy-timeout"
    status = 504
    title = "Swiggy timed out"
    default_detail = "Swiggy took too long to respond. Please try again."
    retriable = False


class SwiggyClientError(SwiggyError):
    """Upstream 4xx (other than auth/scope/rate) or a local schema failure: our defect."""

    slug = "swiggy-request-rejected"
    status = 502
    title = "Swiggy rejected the request"
    default_detail = "Swiggy could not process this request."


class SwiggyToolUnavailable(SwiggyClientError):
    slug = "swiggy-tool-unavailable"
    status = 503
    title = "Swiggy feature unavailable"
    default_detail = "This Swiggy feature is not available for your account right now."


# Known domain failures → user copy. Matched case-insensitively against error.message, which is
# never shown or logged verbatim.
_TOOL_MESSAGE_COPY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bclosed\b|not accepting|unserviceable", re.I), "This restaurant is closed now."),
    (
        re.compile(r"minimum order|min(imum)?[ _-]?order|below minimum", re.I),
        "The cart is below the restaurant's minimum order value.",
    ),
    (
        re.compile(r"coupon.*(online|prepaid)|(online|prepaid).*coupon", re.I),
        "This coupon needs online payment, so it cannot be used with cash.",
    ),
    (re.compile(r"out of stock|unavailable item|sold out", re.I), "An item is out of stock."),
)
GENERIC_TOOL_COPY = "Swiggy could not complete this request."


def tool_copy(message: str | None) -> str:
    for pattern, copy in _TOOL_MESSAGE_COPY:
        if message and pattern.search(message):
            return copy
    return GENERIC_TOOL_COPY


class SwiggyToolError(SwiggyError):
    """HTTP 200 with isError or success:false. Terminal: never retried (ADR 0006)."""

    slug = "swiggy-tool-error"
    status = 422
    title = "Swiggy could not do that"
    default_detail = GENERIC_TOOL_COPY

    def __init__(self, message: str | None = None, report_id: str | None = None) -> None:
        self.upstream_message = message  # kept in memory only; never logged or returned
        self.report_id = report_id
        extra: dict[str, Any] = {"report_id": report_id} if report_id else {}
        super().__init__(tool_copy(message), extra=extra)


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float:
    """Retry-After as seconds (delta-seconds or HTTP-date). Missing or invalid → 30 s."""
    if not value:
        return float(DEFAULT_RETRY_AFTER_SECONDS)
    value = value.strip()
    if value.isdigit():
        return float(min(int(value), MAX_RETRY_AFTER_SECONDS))
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return float(DEFAULT_RETRY_AFTER_SECONDS)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    delta = (when - (now or datetime.now(UTC))).total_seconds()
    return float(min(max(delta, 0.0), MAX_RETRY_AFTER_SECONDS))


def from_http_status(status: int, *, retry_after: str | None = None) -> SwiggyError:
    """Map an upstream HTTP status (>= 400) to a domain error."""
    if status == 401:
        return SwiggyAuthExpired()
    if status == 419:
        return SwiggySessionRevoked()
    if status == 403:
        return SwiggyScopeError()
    if status == 429:
        return SwiggyRateLimited(parse_retry_after(retry_after))
    if status >= 500:
        return SwiggyUpstreamError(timeout=status == 504)
    return SwiggyClientError()


def from_rpc_code(code: int) -> SwiggyError:
    """Map a JSON-RPC error code to a domain error."""
    if code == RPC_UNAUTHENTICATED:
        return SwiggyAuthExpired()
    if code == RPC_FORBIDDEN:
        return SwiggyScopeError()
    if code == RPC_RATE_LIMITED:
        return SwiggyRateLimited()
    if code == RPC_INTERNAL:
        return SwiggyUpstreamError()
    return SwiggyClientError()


def classify(
    *, http_status: int | None, rpc_code: int | None, retry_after: str | None = None
) -> SwiggyError:
    """HTTP status wins when the transport saw one (the SDK turns non-JSON-RPC error bodies into a
    generic -32603); otherwise the JSON-RPC code decides."""
    if http_status is not None and http_status >= 400:
        return from_http_status(http_status, retry_after=retry_after)
    if rpc_code is not None:
        return from_rpc_code(rpc_code)
    return SwiggyUpstreamError()
