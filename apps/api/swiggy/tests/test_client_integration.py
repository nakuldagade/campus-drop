"""SwiggyMcp against the fake server: tools/list, cache, refresh-once + rebuild, every scenario."""

from __future__ import annotations

from typing import Any

import pytest
from django.utils import timezone

from core.models import AuditEvent, User
from swiggy import vault
from swiggy.client import SwiggyMcp
from swiggy.errors import (
    SwiggyAuthExpired,
    SwiggyClientError,
    SwiggyNotConnected,
    SwiggyRateLimited,
    SwiggyReauthRequired,
    SwiggyScopeError,
    SwiggySessionRevoked,
    SwiggyTimeout,
    SwiggyToolError,
    SwiggyToolUnavailable,
    SwiggyUpstreamError,
)
from swiggy.hashing import hash_user_id
from swiggy.models import ConnectionStatus, RevokedReason, SwiggyConnection
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, drive

pytestmark = pytest.mark.django_db

CART_ARGS = {"addressId": "addr-fixture-campus-gate1"}


def _access(user: User) -> str:
    conn = SwiggyConnection.objects.get(user=user)
    return vault.decrypt(conn.access_token_ct)  # type: ignore[arg-type]


def _mcp(user: User, **kw: Any) -> SwiggyMcp:
    return SwiggyMcp(user.pk, registry=ToolRegistry(), **kw)


def test_lists_tools_for_all_four_servers(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    counts = {s: len(drive(mcp.list_tools(s)).tools) for s in ("food", "im", "dineout", "scenes")}
    assert counts == {"food": 20, "im": 16, "dineout": 11, "scenes": 15}
    food = drive(mcp.list_tools("food"))
    assert food.cached
    spec = food.require("get_food_orders")
    assert spec.input_schema["required"] == ["addressId"]
    assert fake.count("food:tools/list") == 1


def test_refresh_flag_bypasses_cache(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    drive(mcp.list_tools("im"))
    listing = drive(mcp.list_tools("im", refresh=True))
    assert not listing.cached
    assert fake.count("im:tools/list") == 2


def test_paginated_tools_list_is_followed(fake: Fake, connected_user: User) -> None:
    fake.state.tools_page_size = 7
    listing = drive(_mcp(connected_user).list_tools("food"))
    assert len(listing.tools) == 20
    assert fake.count("food:tools/list") == 3


def test_call_tool_validates_and_parses(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    payload = drive(mcp.call_tool("food", "get_food_cart", CART_ARGS))
    assert payload["data"]["items"] == []  # empty cart, live shape
    with pytest.raises(SwiggyClientError):
        drive(mcp.call_tool("food", "get_food_cart", {"addressId": 42}))
    with pytest.raises(SwiggyToolUnavailable):
        drive(mcp.call_tool("food", "teleport_food", {}))
    assert fake.count("food:tools/call") == 1  # invalid and missing tools never went upstream


def test_one_audit_row_and_log_line_per_call(fake: Fake, connected_user: User) -> None:
    drive(_mcp(connected_user).call_tool("food", "get_food_cart", CART_ARGS))
    rows = list(AuditEvent.objects.filter(event__startswith="mcp.").order_by("created_at"))
    assert [(r.event, r.tool, r.status) for r in rows] == [
        ("mcp.tools_list", "tools/list", "ok"),
        ("mcp.call", "get_food_cart", "ok"),
    ]
    assert rows[1].hashed_user == hash_user_id(connected_user.pk)
    assert rows[1].server == "food"
    assert rows[0].correlation_id != rows[1].correlation_id


def test_expired_token_refreshes_once_and_rebuilds_transport(
    fake: Fake, connected_user: User
) -> None:
    mcp = _mcp(connected_user)
    old = _access(connected_user)
    fake.state.expire_access(old)
    listing = drive(mcp.list_tools("food"))
    assert len(listing.tools) == 20
    assert fake.count("token_refresh") == 1
    new = _access(connected_user)
    assert new != old
    assert fake.state.access_ok(new)


def test_rpc_unauthenticated_also_refreshes(fake: Fake, connected_user: User) -> None:
    fake.state.arm("mcp", "rpc_unauthenticated")
    assert len(drive(_mcp(connected_user).list_tools("dineout")).tools) == 11
    assert fake.count("token_refresh") == 1


def test_401_after_refresh_is_terminal_and_revokes(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user, extra_headers={"X-Fake-Scenario": "token_expired"})
    with pytest.raises(SwiggyReauthRequired) as info:
        drive(mcp.list_tools("food"))
    assert not isinstance(info.value, SwiggyAuthExpired)
    assert fake.count("token_refresh") == 1
    conn = SwiggyConnection.objects.get(user=connected_user)
    assert conn.status == ConnectionStatus.REVOKED
    assert conn.revoked_reason == RevokedReason.SESSION_REVOKED


def test_session_revoked_419(fake: Fake, connected_user: User) -> None:
    fake.state.arm("mcp", "session_revoked")
    with pytest.raises(SwiggySessionRevoked):
        drive(_mcp(connected_user).list_tools("scenes"))
    conn = SwiggyConnection.objects.get(user=connected_user)
    assert conn.revoked_reason == RevokedReason.SESSION_REVOKED
    assert conn.access_token_ct is None
    assert fake.count("token_refresh") == 0


@pytest.mark.parametrize("scenario", ["forbidden", "rpc_forbidden"])
def test_scope_errors_not_retried(fake: Fake, connected_user: User, scenario: str) -> None:
    fake.state.arm("mcp", scenario, times=5)
    with pytest.raises(SwiggyScopeError):
        drive(_mcp(connected_user).list_tools("food"))
    assert fake.count("food:tools/list") == 1
    assert SwiggyConnection.objects.get(user=connected_user).status == ConnectionStatus.ACTIVE


def test_rate_limited_short_retry_after_is_honoured(
    fake: Fake, connected_user: User, no_sleep: list[float]
) -> None:
    fake.state.arm("mcp", "rate_limited", times=1, retry_after="2")
    listing = drive(_mcp(connected_user).list_tools("food"))
    assert len(listing.tools) == 20
    assert no_sleep == [2.0]  # Retry-After instead of backoff, not both


@pytest.mark.parametrize("scenario", ["rate_limited", "rpc_rate_limited"])
def test_rate_limited_default_30s_surfaces_immediately(
    fake: Fake, connected_user: User, no_sleep: list[float], scenario: str
) -> None:
    fake.state.arm("mcp", scenario, times=5)
    with pytest.raises(SwiggyRateLimited) as info:
        drive(_mcp(connected_user).list_tools("food"))
    assert info.value.retry_after_seconds == 30
    assert no_sleep == []
    assert fake.count("food:tools/list") == 1


@pytest.mark.parametrize("scenario", ["server_error", "rpc_internal"])
def test_upstream_errors_retry_four_times(
    fake: Fake, connected_user: User, no_sleep: list[float], scenario: str
) -> None:
    fake.state.arm("mcp", scenario, times=10)
    with pytest.raises(SwiggyUpstreamError):
        drive(_mcp(connected_user).list_tools("im"))
    assert fake.count("im:tools/list") == 4
    assert len(no_sleep) == 3
    assert AuditEvent.objects.get(event="mcp.tools_list").status == "error"


def test_transient_5xx_recovers(fake: Fake, connected_user: User, no_sleep: list[float]) -> None:
    fake.state.arm("mcp", "server_error", times=2)
    payload = drive(_mcp(connected_user).call_tool("food", "get_food_cart", CART_ARGS))
    assert payload["success"] is True
    assert len(no_sleep) == 2


def test_never_class_makes_one_attempt(
    fake: Fake, connected_user: User, no_sleep: list[float]
) -> None:
    mcp = _mcp(connected_user)
    drive(mcp.list_tools("food"))
    fake.state.arm("mcp", "server_error", times=5)
    with pytest.raises(SwiggyUpstreamError):
        drive(mcp.call_tool("food", "get_food_cart", CART_ARGS, retry_class="never"))
    assert fake.count("food:tools/call") == 1
    assert no_sleep == []


def test_never_class_401_refreshes_but_does_not_resend(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    drive(mcp.list_tools("food"))
    fake.state.arm("mcp", "rpc_unauthenticated")
    with pytest.raises(SwiggyUpstreamError):  # ambiguous: caller must check-then-retry
        drive(mcp.call_tool("food", "get_food_cart", CART_ARGS, retry_class="never"))
    assert fake.count("token_refresh") == 1
    assert fake.count("food:tools/call") == 1
    assert drive(mcp.call_tool("food", "get_food_cart", CART_ARGS))["success"] is True


def test_bad_request_is_client_error_without_retry(
    fake: Fake, connected_user: User, no_sleep: list[float]
) -> None:
    fake.state.arm("mcp", "bad_request", times=5)
    with pytest.raises(SwiggyClientError):
        drive(_mcp(connected_user).list_tools("food"))
    assert fake.count("food:tools/list") == 1


@pytest.mark.parametrize("scenario", ["tool_error", "success_false"])
def test_tool_errors_are_terminal(fake: Fake, connected_user: User, scenario: str) -> None:
    mcp = _mcp(connected_user)
    drive(mcp.list_tools("food"))
    fake.state.arm("mcp", scenario, times=5)
    with pytest.raises(SwiggyToolError) as info:
        drive(mcp.call_tool("food", "flush_food_cart"))
    assert fake.count("food:tools/call") == 1
    if scenario == "success_false":
        assert info.value.report_id == "FAKE-REPORT-0001"
        assert info.value.detail == "The cart is below the restaurant's minimum order value."
    event = AuditEvent.objects.get(event="mcp.call")
    assert (event.status, event.error_class) == ("error", "SwiggyToolError")


def test_upstream_down_is_upstream_error(
    fake: Fake, connected_user: User, no_sleep: list[float], settings: Any
) -> None:
    settings.SWIGGY_MCP_BASE = "http://127.0.0.1:9"
    with pytest.raises(SwiggyUpstreamError):
        drive(_mcp(connected_user).list_tools("food"))
    assert len(no_sleep) == 3


def test_per_call_timeout_becomes_swiggy_timeout(
    fake: Fake, connected_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    import swiggy.retry as retry_module

    monkeypatch.setattr(retry_module, "PER_CALL_TIMEOUT_SECONDS", 0.001)
    with pytest.raises(SwiggyTimeout):
        drive(_mcp(connected_user).list_tools("food"))


def test_not_connected(fake: Fake, make_user: Any) -> None:
    user = make_user("lonely")
    with pytest.raises(SwiggyNotConnected):
        drive(_mcp(user).list_tools("food"))


def test_grant_is_reused_within_unit_of_work(fake: Fake, connected_user: User) -> None:
    mcp = _mcp(connected_user)
    first = drive(mcp.grant())
    assert drive(mcp.grant()) is first
    assert first.access_token == _access(connected_user)
    assert timezone.now() < SwiggyConnection.objects.get(user=connected_user).expires_at  # type: ignore[operator]
