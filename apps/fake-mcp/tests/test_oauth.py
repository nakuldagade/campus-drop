"""Fake OAuth endpoints mirror the live paths and behave like an OAuth 2.1 PKCE server."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

from fake_mcp.state import ACCESS_TTL_SECONDS, REFRESH_EXPIRES_IN, FakeState, s256
from tests.conftest import REDIRECT, VERIFIER


def _register(client: TestClient) -> str:
    response = client.post(
        "/auth/register",
        json={"redirect_uris": [REDIRECT], "client_name": "Campus Drop", "grant_types": []},
    )
    assert response.status_code == 201
    client_id: str = response.json()["client_id"]
    return client_id


def _authorize(client: TestClient, client_id: str, **extra: str) -> dict[str, list[str]]:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": s256(VERIFIER),
        "code_challenge_method": "S256",
        "state": "st-123",
        "scope": "mcp:tools mcp:resources mcp:prompts",
        **extra,
    }
    response = client.get("/auth/authorize", params=params)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(REDIRECT + "?")
    return parse_qs(urlsplit(location).query)


def _code_grant(client: TestClient) -> dict[str, object]:
    client_id = _register(client)
    code = _authorize(client, client_id)["code"][0]
    response = client.post(
        "/auth/token",
        json={
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": VERIFIER,
            "redirect_uri": REDIRECT,
        },
    )
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def test_metadata_documents(client: TestClient) -> None:
    meta = client.get("/.well-known/oauth-authorization-server").json()
    base = "http://testserver"
    assert meta["issuer"] == base
    assert meta["token_endpoint"] == f"{base}/auth/token"
    assert meta["registration_endpoint"] == f"{base}/auth/register"
    assert meta["code_challenge_methods_supported"] == ["S256"]
    resource = client.get("/.well-known/oauth-protected-resource").json()
    assert resource["authorization_servers"] == [base]


def test_public_base_override_only_changes_authorize(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_PUBLIC_BASE_URL", "http://localhost:8765/")
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["authorization_endpoint"] == "http://localhost:8765/auth/authorize"
    assert meta["token_endpoint"] == "http://testserver/auth/token"


def test_register_requires_redirect_uris(client: TestClient, state: FakeState) -> None:
    assert client.post("/auth/register", json={"client_name": "x"}).status_code == 400
    assert client.post("/auth/register", content=b"nope").status_code == 400
    assert state.count("register") == 0


def test_authorize_issues_code_and_echoes_state(client: TestClient) -> None:
    query = _authorize(client, _register(client))
    assert query["state"] == ["st-123"]
    assert query["code"][0].startswith("fake-code-")


def test_authorize_never_redirects_to_unregistered_uri(client: TestClient) -> None:
    client_id = _register(client)
    response = client.get(
        "/auth/authorize",
        params={"client_id": client_id, "redirect_uri": "https://evil.example/cb"},
    )
    assert response.status_code == 400
    assert "location" not in response.headers


def test_authorize_rejects_missing_pkce_and_supports_deny(client: TestClient) -> None:
    client_id = _register(client)
    assert _authorize(client, client_id, code_challenge_method="plain")["error"] == [
        "invalid_request"
    ]
    assert _authorize(client, client_id, fake_deny="1")["error"] == ["access_denied"]


def test_code_grant_returns_live_shaped_tokens(client: TestClient) -> None:
    body = _code_grant(client)
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == ACCESS_TTL_SECONDS
    assert body["scope"] == "mcp:tools mcp:resources mcp:prompts"
    assert body["access_token"] != body["refresh_token"]


def test_code_is_single_use_and_pkce_checked(client: TestClient) -> None:
    client_id = _register(client)
    code = _authorize(client, client_id)["code"][0]
    bad = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": "w" * 64,
        "redirect_uri": REDIRECT,
    }
    assert client.post("/auth/token", json=bad).json()["error"] == "invalid_grant"
    wrong_redirect = {**bad, "code_verifier": VERIFIER, "redirect_uri": "http://other/cb"}
    assert client.post("/auth/token", json=wrong_redirect).json()["error"] == "invalid_grant"
    good = {**bad, "code_verifier": VERIFIER}
    assert client.post("/auth/token", json=good).status_code == 200
    assert client.post("/auth/token", json=good).json()["error"] == "invalid_grant"


def test_refresh_rotates(client: TestClient) -> None:
    first = _code_grant(client)
    response = client.post(
        "/auth/token", json={"grant_type": "refresh_token", "refresh_token": first["refresh_token"]}
    )
    body = response.json()
    assert body["expires_in"] == REFRESH_EXPIRES_IN
    assert body["refresh_token"] == body["access_token"]  # live currently returns them equal
    state: FakeState = client.app.state.fake  # type: ignore[attr-defined]
    issued = state.access[body["access_token"]]
    # expires_in is the real lifetime of the refreshed token, not a different TTL.
    assert abs(issued.expires_at - (state.clock() + REFRESH_EXPIRES_IN)) < 5
    first_entry = state.access[str(first["access_token"])]
    assert abs(first_entry.expires_at - (state.clock() + ACCESS_TTL_SECONDS)) < 5
    replay = client.post(
        "/auth/token", json={"grant_type": "refresh_token", "refresh_token": first["refresh_token"]}
    )
    assert replay.status_code == 400
    assert replay.json()["error"] == "invalid_grant"


def test_token_endpoint_validation(client: TestClient) -> None:
    assert client.post("/auth/token", content=b"grant_type=x").json()["error"] == "invalid_request"
    assert (
        client.post("/auth/token", json={"grant_type": "password"}).json()["error"]
        == "unsupported_grant_type"
    )


@pytest.mark.parametrize(
    ("scenario", "status", "error"),
    [("server_error", 500, "server_error"), ("invalid_grant", 400, "invalid_grant")],
)
def test_token_scenarios(client: TestClient, scenario: str, status: int, error: str) -> None:
    response = client.post(
        "/auth/token", json={"grant_type": "refresh_token"}, headers={"X-Fake-Scenario": scenario}
    )
    assert response.status_code == status
    assert response.json()["error"] == error


def test_armed_no_expires_in_and_bad_json(client: TestClient, state: FakeState) -> None:
    state.arm("token", "no_expires_in")
    first = _code_grant(client)
    assert "expires_in" not in first
    state.arm("token", "bad_json")
    assert client.post("/auth/token", json={}).text == "not json"


def test_logout_revokes_session(client: TestClient, state: FakeState) -> None:
    access = str(_code_grant(client)["access_token"])
    assert state.access_ok(access)
    response = client.post("/auth/logout", headers={"Authorization": f"Bearer {access}"})
    assert response.json() == {"success": True}
    assert not state.access_ok(access)
    assert client.post("/auth/logout").status_code == 401


def test_register_and_logout_scenarios(client: TestClient, state: FakeState) -> None:
    state.arm("register", "server_error")
    assert client.post("/auth/register", json={"redirect_uris": [REDIRECT]}).status_code == 500
    state.arm("logout", "server_error")
    assert client.post("/auth/logout").status_code == 500


def test_scenario_admin_endpoints(client: TestClient, state: FakeState) -> None:
    assert client.post("/_fake/scenario", json={"scenario": "nope"}).status_code == 400
    assert client.post(
        "/_fake/scenario", json={"target": "mcp", "scenario": "rate_limited", "times": 2}
    ).json() == {"armed": True}
    assert state.take("mcp") is not None
    assert client.post("/_fake/reset").json() == {"reset": True}
    assert state.take("mcp") is None


def test_arm_rejects_unknown(state: FakeState) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        state.arm("token", "rate_limited")


def test_expire_and_unknown_tokens(state: FakeState) -> None:
    assert state.refresh_grant("missing") is None
    state.expire_access("missing")  # no-op
    assert not state.logout("missing")
