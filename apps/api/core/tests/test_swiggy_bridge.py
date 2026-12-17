import sys
import types
from datetime import timedelta
from typing import Any

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone
from structlog.testing import capture_logs

from core.models import User
from core.services import swiggy_bridge
from swiggy.models import ConnectionStatus, SwiggyConnection, SwiggyOAuthClient

pytestmark = pytest.mark.django_db


def _connect(user: User, *, active: bool = True) -> SwiggyConnection:
    client = SwiggyOAuthClient.objects.create(
        issuer="https://example.test",
        client_id="c",
        redirect_uri="http://localhost/cb",
        registered_at=timezone.now(),
    )
    now = timezone.now()
    if active:
        return SwiggyConnection.objects.create(
            user=user,
            oauth_client=client,
            access_token_ct=b"x",
            expires_at=now + timedelta(hours=1),
            connected_at=now,
            scope="mcp:tools",
        )
    return SwiggyConnection.objects.create(
        user=user,
        oauth_client=client,
        status=ConnectionStatus.REVOKED,
        revoked_at=now,
        connected_at=now,
    )


def test_no_connection_gives_none_and_not_connected(user: User) -> None:
    assert swiggy_bridge.get_connection(user) is None
    assert swiggy_bridge.connection_summary(user) is None
    assert swiggy_bridge.is_connected(user) is False


def test_active_connection_summary_has_no_tokens(user: User) -> None:
    _connect(user)
    summary = swiggy_bridge.connection_summary(user)
    assert summary is not None and summary["connected"] is True
    assert summary["scope"] == "mcp:tools" and summary["revoked_at"] is None
    assert not any("token" in k for k in summary)
    assert swiggy_bridge.is_connected(user) is True


def test_revoked_connection_is_not_connected(user: User) -> None:
    _connect(user, active=False)
    summary = swiggy_bridge.connection_summary(user)
    assert summary is not None and summary["connected"] is False
    assert summary["scope"] is None and summary["revoked_at"] is not None
    assert swiggy_bridge.is_connected(user) is False


def _fake_services(monkeypatch: pytest.MonkeyPatch, hook: Any) -> None:
    fake = types.ModuleType("swiggy.services")
    fake.revoke_for_user = hook  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "swiggy.services", fake)


def test_revoke_runs_sync_hook(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[User] = []
    _fake_services(monkeypatch, seen.append)
    async_to_sync(swiggy_bridge.revoke_for_user)(user)
    assert seen == [user]


def test_revoke_failure_logs_warning_and_does_not_raise(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_user: User) -> None:
        raise RuntimeError("upstream down")

    _fake_services(monkeypatch, boom)
    with capture_logs() as logs:
        async_to_sync(swiggy_bridge.revoke_for_user)(user)
    assert [(e["event"], e["log_level"]) for e in logs] == [("swiggy_revoke_failed", "warning")]


def test_import_error_is_a_warning_not_silent(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "swiggy.services", None)  # import raises ImportError
    with capture_logs() as logs:
        async_to_sync(swiggy_bridge.revoke_for_user)(user)
    assert [(e["event"], e["log_level"], e["error_class"]) for e in logs] == [
        ("swiggy_revoke_failed", "warning", "ModuleNotFoundError")
    ]
