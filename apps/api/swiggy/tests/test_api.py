"""Swiggy endpoints (contract §3, 9-13): auth, CSRF, redirects, problem types, never tokens."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client
from pytest_django.fixtures import Settings as SettingsWrapper

from core.models import User
from core.testing import ApiClient
from swiggy import vault
from swiggy.models import ConnectionStatus, SwiggyConnection
from swiggy.tests.conftest import Fake, authorize, connect

pytestmark = pytest.mark.django_db
FRONTEND = "http://localhost:5173"
CALLBACK = "/api/v1/auth/swiggy/callback"


def _problem(response: Any, status: int, slug: str) -> dict[str, Any]:
    assert response.status_code == status, response.content
    assert response["Content-Type"] == "application/problem+json"
    body: dict[str, Any] = response.json()
    assert body["type"] == f"urn:campus-drop:problem:{slug}"
    return body


# ------------------------------------------------------------------------- connect
def test_connect_requires_sign_in(api: ApiClient) -> None:
    _problem(api.get("/swiggy/connect"), 401, "unauthenticated")


def test_connect_returns_authorize_url(fake: Fake, signed_in: ApiClient) -> None:
    response = signed_in.get("/swiggy/connect?return_to=/rooms/new")
    assert response.status_code == 200
    body = response.json()
    assert body["authorize_url"].startswith(f"{fake.base}/auth/authorize?")
    assert datetime.fromisoformat(body["expires_at"])
    assert response["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "bad",
    ["//evil.com", "https://evil.com", "/%2F%2Fevil.com", "/a/../b", "/x?y", "javascript:alert(1)"],
)
def test_connect_rejects_non_relative_return_to(fake: Fake, signed_in: ApiClient, bad: str) -> None:
    body = _problem(signed_in.get(f"/swiggy/connect?return_to={bad}"), 422, "validation-error")
    assert body["errors"][0]["loc"][-1] == "return_to"


def test_connect_discovery_failure_is_502(signed_in: ApiClient, settings: SettingsWrapper) -> None:
    settings.SWIGGY_MCP_BASE = "http://127.0.0.1:9"
    _problem(signed_in.get("/swiggy/connect"), 502, "swiggy-upstream-error")


# ------------------------------------------------------------------------- callback
def _start(client: ApiClient, return_to: str = "") -> dict[str, str]:
    suffix = f"?return_to={return_to}" if return_to else ""
    return authorize(client.get(f"/swiggy/connect{suffix}").json()["authorize_url"])


def _location(response: Any) -> str:
    assert response.status_code == 302
    location: str = response["Location"]
    return location


def test_full_browser_flow_redirects_to_stored_return_to(
    fake: Fake, signed_in: ApiClient, user: User
) -> None:
    q = _start(signed_in, "/rooms/new")
    response = signed_in.http.get(CALLBACK, {"code": q["code"], "state": q["state"]})
    assert _location(response) == f"{FRONTEND}/rooms/new?swiggy=connected"
    conn = SwiggyConnection.objects.get(user=user)
    assert conn.status == ConnectionStatus.ACTIVE


def test_callback_ignores_redirect_params_in_query(fake: Fake, signed_in: ApiClient) -> None:
    q = _start(signed_in)
    response = signed_in.http.get(
        CALLBACK,
        {
            "code": q["code"],
            "state": q["state"],
            "return_to": "https://evil.example",
            "next": "//evil.example",
            "redirect_uri": "https://evil.example",
        },
    )
    assert _location(response) == f"{FRONTEND}/profile?swiggy=connected"


@pytest.mark.parametrize(
    ("params", "reason"),
    [
        ({}, "state_invalid"),
        ({"state": "forged", "code": "x"}, "state_invalid"),
        ({"error": "access_denied", "error_description": "<script>x</script>"}, "access_denied"),
    ],
)
def test_callback_failures_use_fixed_reasons(
    fake: Fake, signed_in: ApiClient, params: dict[str, str], reason: str
) -> None:
    location = _location(signed_in.http.get(CALLBACK, params))
    assert location == f"{FRONTEND}/profile?swiggy=error&reason={reason}"
    assert "script" not in location


def test_callback_replay_and_exchange_failures(fake: Fake, signed_in: ApiClient) -> None:
    q = _start(signed_in)
    signed_in.http.get(CALLBACK, q)
    replay = _location(signed_in.http.get(CALLBACK, q))
    assert replay.endswith("reason=state_invalid")
    q = _start(signed_in)
    bad = _location(signed_in.http.get(CALLBACK, {"state": q["state"], "code": "wrong"}))
    assert bad.endswith("reason=exchange_failed")
    q = _start(signed_in)
    fake.state.arm("token", "server_error")
    down = _location(signed_in.http.get(CALLBACK, q))
    assert down.endswith("reason=upstream_unavailable")


def test_callback_without_session(fake: Fake, signed_in: ApiClient) -> None:
    q = _start(signed_in)
    anonymous = Client()
    location = _location(anonymous.get(CALLBACK, q))
    assert location == f"{FRONTEND}/signin?swiggy=error&reason=not_signed_in"


def test_callback_rate_limit_still_redirects(
    fake: Fake, signed_in: ApiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.errors import RateLimited

    async def limited(*args: Any, **kwargs: Any) -> None:
        raise RateLimited()

    monkeypatch.setattr("swiggy.api.ratelimit.enforce", limited)
    location = _location(signed_in.http.get(CALLBACK, {"state": "x"}))
    assert location.startswith(f"{FRONTEND}/profile?swiggy=error")


def test_every_callback_location_is_on_frontend_origin(fake: Fake, signed_in: ApiClient) -> None:
    attempts = [
        {"state": "s", "code": "c"},
        {"error": "x"},
        {"state": "//evil.com"},
        {"state": "https://evil.com", "code": "https://evil.com"},
    ]
    for params in attempts:
        location = _location(signed_in.http.get(CALLBACK, params))
        parts = urlsplit(location)
        assert f"{parts.scheme}://{parts.netloc}" == FRONTEND
        assert parse_qs(parts.query)["reason"][0] in {
            "access_denied",
            "state_invalid",
            "state_expired",
            "exchange_failed",
            "upstream_unavailable",
            "not_signed_in",
        }


# ------------------------------------------------------------------------- status / disconnect
def test_status_never_exposes_tokens(fake: Fake, signed_in: ApiClient, user: User) -> None:
    assert signed_in.get("/swiggy/status").json() == {
        "connected": False,
        "connected_at": None,
        "expires_at": None,
        "scope": None,
    }
    connect(user)
    response = signed_in.get("/swiggy/status")
    body = response.json()
    assert body["connected"] is True
    assert body["scope"] == "mcp:tools mcp:resources mcp:prompts"
    conn = SwiggyConnection.objects.get(user=user)
    access = vault.decrypt(conn.access_token_ct)  # type: ignore[arg-type]
    refresh = vault.decrypt(conn.refresh_token_ct)  # type: ignore[arg-type]
    raw = response.content.decode()
    assert access not in raw
    assert refresh not in raw
    assert "client_id" not in raw


def test_status_requires_sign_in(api: ApiClient) -> None:
    _problem(api.get("/swiggy/status"), 401, "unauthenticated")


def test_disconnect_requires_csrf(fake: Fake, signed_in: ApiClient, user: User) -> None:
    connect(user)
    response = signed_in.http.post("/api/v1/swiggy/disconnect")  # no X-CSRFToken header
    _problem(response, 403, "csrf-failed")
    assert SwiggyConnection.objects.get(user=user).status == ConnectionStatus.ACTIVE


def test_disconnect_is_idempotent(fake: Fake, signed_in: ApiClient, user: User) -> None:
    connect(user)
    first = signed_in.post("/swiggy/disconnect")
    assert first.status_code == 200
    assert first.json() == {"connected": False, "upstream_revoked": True}
    second = signed_in.post("/swiggy/disconnect")
    assert second.json() == {"connected": False, "upstream_revoked": False}
    assert signed_in.get("/swiggy/status").json()["connected"] is False


def test_dev_tools_absent_without_debug(fake: Fake, signed_in: ApiClient) -> None:
    _problem(signed_in.get("/dev/swiggy/tools"), 404, "not-found")


# ------------------------------------------------------------------------- dev tools (DEBUG)
@pytest.fixture
def dev_client(settings: SettingsWrapper, make_user: Callable[[str], User]) -> tuple[Client, User]:
    settings.ROOT_URLCONF = "swiggy.tests.urls_dev"
    settings.DEBUG = True
    user = make_user("dev")
    client = Client()
    client.force_login(user)
    return client, user


def test_dev_tools_requires_connection(fake: Fake, dev_client: tuple[Client, User]) -> None:
    client, _ = dev_client
    _problem(client.get("/api/v1/dev/swiggy/tools"), 409, "swiggy-not-connected")


def test_dev_tools_lists_all_four_servers(fake: Fake, dev_client: tuple[Client, User]) -> None:
    client, user = dev_client
    connect(user)
    body = client.get("/api/v1/dev/swiggy/tools").json()
    assert body["mode"] == "fake"
    assert [s["server"] for s in body["servers"]] == ["food", "im", "dineout", "scenes"]
    assert [s["tool_count"] for s in body["servers"]] == [20, 16, 11, 15]
    food = body["servers"][0]
    assert food["status"] == "ok"
    assert food["cached"] is False
    tool = next(t for t in food["tools"] if t["name"] == "get_food_orders")
    assert tool["input_schema"]["required"] == ["addressId"]
    assert set(tool) == {
        "name",
        "title",
        "description",
        "input_schema",
        "output_schema",
        "annotations",
    }
    again = client.get("/api/v1/dev/swiggy/tools?server=im").json()
    assert [s["server"] for s in again["servers"]] == ["im"]
    assert again["servers"][0]["cached"] is True
    fresh = client.get("/api/v1/dev/swiggy/tools?server=im&refresh=true").json()
    assert fresh["servers"][0]["cached"] is False


def test_dev_tools_one_failing_server_does_not_fail_request(
    fake: Fake, dev_client: tuple[Client, User], no_sleep: list[float]
) -> None:
    client, user = dev_client
    connect(user)
    fake.state.arm("mcp", "server_error", times=4)  # food exhausts its 4 attempts
    body = client.get("/api/v1/dev/swiggy/tools").json()
    statuses = {s["server"]: s["status"] for s in body["servers"]}
    assert statuses == {"food": "error", "im": "ok", "dineout": "ok", "scenes": "ok"}
    assert body["servers"][0]["error"] == {
        "type": "urn:campus-drop:problem:swiggy-upstream-error",
        "title": "Swiggy is unavailable",
    }
    assert body["servers"][0]["tools"] == []


def test_dev_tools_reauth_fails_whole_request(fake: Fake, dev_client: tuple[Client, User]) -> None:
    client, user = dev_client
    connect(user)
    fake.state.arm("mcp", "token_expired", times=2)
    _problem(client.get("/api/v1/dev/swiggy/tools"), 409, "swiggy-reauth-required")


def test_dev_tools_rejects_unknown_server(fake: Fake, dev_client: tuple[Client, User]) -> None:
    client, _ = dev_client
    _problem(client.get("/api/v1/dev/swiggy/tools?server=payments"), 422, "validation-error")


def test_dev_tools_404_if_debug_turned_off(
    fake: Fake, dev_client: tuple[Client, User], settings: SettingsWrapper
) -> None:
    client, _ = dev_client
    settings.DEBUG = False
    _problem(client.get("/api/v1/dev/swiggy/tools"), 404, "not-found")
