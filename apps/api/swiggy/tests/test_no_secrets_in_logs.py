"""DPDP: logs and audit rows never contain tokens, codes, verifiers, state or tool payloads."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from django.utils import timezone
from structlog.testing import capture_logs

from core.models import AuditEvent, User
from swiggy import oauth, vault
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyToolError
from swiggy.models import OAuthState, SwiggyConnection
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, authorize, drive

pytestmark = pytest.mark.django_db

ALLOWED_MCP_KEYS = {
    "event",
    "log_level",
    "correlation_id",
    "request_id",
    "server",
    "tool",
    "hashed_user",
    "duration_ms",
    "status",
    "attempts",
    "error_class",
    "report_id",
}


def test_full_lifecycle_logs_are_secret_free(
    fake: Fake, make_user: object, caplog: pytest.LogCaptureFixture
) -> None:
    user: User = make_user("logs")  # type: ignore[operator]
    secrets: set[str] = set()
    caplog.set_level(logging.DEBUG)  # root at DEBUG: the payload-logger pin must still hold
    with capture_logs() as logs:
        url, _ = oauth.start_authorization(user, None)
        q = authorize(url)
        secrets |= {q["code"], q["state"]}
        secrets.add(vault.decrypt(OAuthState.objects.get().code_verifier_ct))
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
        conn = SwiggyConnection.objects.get(user=user)
        secrets.add(vault.decrypt(conn.access_token_ct))  # type: ignore[arg-type]
        secrets.add(vault.decrypt(conn.refresh_token_ct))  # type: ignore[arg-type]
        SwiggyConnection.objects.filter(user=user).update(
            expires_at=timezone.now() + timedelta(seconds=10)
        )

        async def calls() -> None:
            mcp = SwiggyMcp(user.pk, registry=ToolRegistry())
            await mcp.call_tool("food", "get_food_cart", {"addressId": "addr-fixture-campus-gate1"})
            with pytest.raises(SwiggyToolError):  # the stateful fake rejects unknown addresses
                await mcp.call_tool("food", "get_food_cart", {"addressId": "ADDR-PRIVATE-77"})
            fake.state.arm("mcp", "success_false")
            with pytest.raises(SwiggyToolError):
                await mcp.call_tool("food", "flush_food_cart")

        drive(calls())
        conn = SwiggyConnection.objects.get(user=user)
        secrets.add(vault.decrypt(conn.access_token_ct))  # type: ignore[arg-type]
        secrets.add(vault.decrypt(conn.refresh_token_ct))  # type: ignore[arg-type]
        oauth.disconnect(user)

    secrets.discard("")
    payload_markers = {"ADDR-PRIVATE-77", "Minimum order value not met", "Share this id"}
    blob = repr(logs) + caplog.text
    for value in secrets | payload_markers:
        assert value not in blob
    mcp_lines = [line for line in logs if line["event"] == "swiggy.mcp_call"]
    assert mcp_lines
    for line in mcp_lines:
        assert set(line) <= ALLOWED_MCP_KEYS
    audit_blob = repr(list(AuditEvent.objects.values()))
    for value in secrets | payload_markers:
        assert value not in audit_blob


def test_sdk_and_http_loggers_are_pinned_above_debug() -> None:
    from swiggy.client import PAYLOAD_LOGGERS

    for name in PAYLOAD_LOGGERS:
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
