"""Every upstream → domain mapping branch (ADR 0006) and its problem+json status."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from core.errors import DomainError
from swiggy import errors as e


@pytest.mark.parametrize(
    ("status", "cls"),
    [
        (401, e.SwiggyAuthExpired),
        (419, e.SwiggySessionRevoked),
        (403, e.SwiggyScopeError),
        (429, e.SwiggyRateLimited),
        (500, e.SwiggyUpstreamError),
        (502, e.SwiggyUpstreamError),
        (503, e.SwiggyUpstreamError),
        (504, e.SwiggyUpstreamError),
        (400, e.SwiggyClientError),
        (404, e.SwiggyClientError),
        (422, e.SwiggyClientError),
    ],
)
def test_http_status_mapping(status: int, cls: type[e.SwiggyError]) -> None:
    err = e.from_http_status(status)
    assert type(err) is cls


def test_http_504_is_flagged_as_timeout() -> None:
    err = e.from_http_status(504)
    assert isinstance(err, e.SwiggyUpstreamError)
    assert err.timeout is True
    assert isinstance(e.from_http_status(500), e.SwiggyUpstreamError)
    assert e.from_http_status(500).timeout is False  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("code", "cls"),
    [
        (-32001, e.SwiggyAuthExpired),
        (-32003, e.SwiggyScopeError),
        (-32000, e.SwiggyRateLimited),
        (-32603, e.SwiggyUpstreamError),
        (-32602, e.SwiggyClientError),
        (-32601, e.SwiggyClientError),
    ],
)
def test_rpc_code_mapping(code: int, cls: type[e.SwiggyError]) -> None:
    assert type(e.from_rpc_code(code)) is cls


def test_classify_prefers_http_status_over_generic_rpc() -> None:
    err = e.classify(http_status=429, rpc_code=-32603, retry_after="7")
    assert isinstance(err, e.SwiggyRateLimited)
    assert err.retry_after == 7
    assert isinstance(e.classify(http_status=None, rpc_code=-32003), e.SwiggyScopeError)
    assert isinstance(e.classify(http_status=200, rpc_code=None), e.SwiggyUpstreamError)


@pytest.mark.parametrize(
    ("cls", "slug", "status"),
    [
        (e.SwiggyNotConnected, "swiggy-not-connected", 409),
        (e.SwiggyReauthRequired, "swiggy-reauth-required", 409),
        (e.SwiggyAuthExpired, "swiggy-reauth-required", 409),
        (e.SwiggySessionRevoked, "swiggy-reauth-required", 409),
        (e.SwiggyScopeError, "swiggy-scope-insufficient", 409),
        (e.SwiggyRateLimited, "swiggy-rate-limited", 503),
        (e.SwiggyUpstreamError, "swiggy-upstream-error", 502),
        (e.SwiggyTimeout, "swiggy-timeout", 504),
        (e.SwiggyClientError, "swiggy-request-rejected", 502),
        (e.SwiggyToolUnavailable, "swiggy-tool-unavailable", 503),
        (e.SwiggyToolError, "swiggy-tool-error", 422),
    ],
)
def test_problem_types_match_contract(cls: type[e.SwiggyError], slug: str, status: int) -> None:
    err = cls()
    assert isinstance(err, DomainError)
    assert (err.slug, err.status) == (slug, status)


def test_rate_limited_carries_retry_after_header_value() -> None:
    err = e.SwiggyRateLimited(12.4)
    assert err.retry_after_seconds == 12
    assert e.SwiggyRateLimited(0.2).retry_after_seconds == 1


def test_retriable_flags() -> None:
    assert e.SwiggyUpstreamError().retriable
    assert e.SwiggyRateLimited().retriable
    for cls in (
        e.SwiggyTimeout,
        e.SwiggyClientError,
        e.SwiggyToolError,
        e.SwiggyScopeError,
        e.SwiggyReauthRequired,
    ):
        assert not cls().retriable


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, 30.0),
        ("", 30.0),
        ("5", 5.0),
        ("99999", 3600.0),
        ("garbage", 30.0),
        ("Tue, 15 Dec 2026 10:00:20 GMT", 20.0),
        ("Tue, 15 Dec 2026 09:59:00 GMT", 0.0),
    ],
)
def test_parse_retry_after(value: str | None, expected: float) -> None:
    now = datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC)
    assert e.parse_retry_after(value, now=now) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("message", "copy", "reason"),
    [
        ("Restaurant is closed right now", "This restaurant is closed now.", "restaurant_closed"),
        (
            "Minimum order value not met",
            "The cart is below the restaurant's minimum order value.",
            "min_order",
        ),
        (
            "Coupon valid only for online payment",
            "This coupon needs online payment, so it cannot be used with cash.",
            "coupon_online_only",
        ),
        ("Item out of stock", "An item is out of stock.", "item_out_of_stock"),
        ("Something odd happened", e.GENERIC_TOOL_COPY, "unknown"),
        (None, e.GENERIC_TOOL_COPY, "unknown"),
    ],
)
def test_tool_error_maps_message_to_copy_and_never_echoes(
    message: str | None, copy: str, reason: str
) -> None:
    err = e.SwiggyToolError(message, report_id="R-1")
    assert err.detail == copy
    assert err.reason == reason
    assert err.extra == {"reason": reason, "report_id": "R-1"}
    if message and copy == e.GENERIC_TOOL_COPY:
        assert message not in err.detail


def test_tool_error_without_report_id_carries_only_the_reason() -> None:
    assert e.SwiggyToolError("x").extra == {"reason": "unknown"}
    assert e.SwiggyToolError("The cart has changed").reason == "cart_changed"
