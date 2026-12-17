"""OAuth against the fake server: discovery, DCR once, PKCE + state, exchange, refresh, logout."""

from __future__ import annotations

import base64
import hashlib
import random
import threading
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.utils import timezone
from pytest_django.fixtures import Settings as SettingsWrapper

from core.models import AuditEvent, User
from swiggy import oauth, vault
from swiggy.errors import (
    SwiggyNotConnected,
    SwiggyRateLimited,
    SwiggyReauthRequired,
    SwiggyUpstreamError,
)
from swiggy.hashing import hash_state
from swiggy.models import (
    ConnectionStatus,
    OAuthState,
    RevokedReason,
    SwiggyConnection,
    SwiggyOAuthClient,
)
from swiggy.retry import PER_CALL_TIMEOUT_SECONDS
from swiggy.tests.conftest import Fake, authorize, connect

pytestmark = pytest.mark.django_db
Reason = oauth.CallbackReason


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def _conn(user: User) -> SwiggyConnection:
    return SwiggyConnection.objects.get(user=user)


# ------------------------------------------------------------------------- mode / discovery
def test_mcp_base_parity_checks(settings: SettingsWrapper) -> None:
    settings.MCP_MODE = "fake"
    settings.SWIGGY_MCP_BASE = "https://mcp.swiggy.com"
    with pytest.raises(ImproperlyConfigured):
        oauth.mcp_base()
    settings.MCP_MODE = "live"
    settings.SWIGGY_MCP_BASE = "http://localhost:8765"
    with pytest.raises(ImproperlyConfigured):
        oauth.mcp_base()
    settings.SWIGGY_MCP_BASE = "https://mcp.swiggy.com/"
    assert oauth.mcp_base() == "https://mcp.swiggy.com"
    settings.MCP_MODE = "other"
    with pytest.raises(ImproperlyConfigured):
        oauth.mcp_base()


def test_discovery_reads_metadata_and_caches(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    real = oauth.http_client

    def counting() -> httpx.Client:
        nonlocal calls
        calls += 1
        return real()

    monkeypatch.setattr(oauth, "http_client", counting)
    meta = oauth.discover()
    assert meta.issuer == fake.base
    assert meta.token_endpoint == f"{fake.base}/auth/token"
    assert meta.registration_endpoint == f"{fake.base}/auth/register"
    assert meta.logout_endpoint == f"{fake.base}/auth/logout"
    assert oauth.discover() == meta
    assert calls == 1


def test_discovery_expires_after_ttl(fake: Fake) -> None:
    now = [0.0]
    oauth.discover(clock=lambda: now[0])
    now[0] += oauth.DISCOVERY_TTL_SECONDS + 1
    assert oauth.discover(clock=lambda: now[0]).issuer == fake.base


def test_cross_origin_secret_endpoints_fall_back(settings: SettingsWrapper) -> None:
    settings.MCP_MODE = "live"
    base = "https://mcp.swiggy.com"
    meta = {
        "token_endpoint": "https://evil.example/token",
        "authorization_endpoint": "http://mcp.swiggy.com/auth/authorize",
        "registration_endpoint": 42,
    }
    assert oauth._pick_endpoint(meta, "token_endpoint", base, same_origin=True) == (
        f"{base}/auth/token"
    )
    assert oauth._pick_endpoint(meta, "authorization_endpoint", base, same_origin=False) == (
        f"{base}/auth/authorize"
    )
    assert oauth._pick_endpoint(meta, "registration_endpoint", base, same_origin=True) == (
        f"{base}/auth/register"
    )
    ok = {"token_endpoint": f"{base}/oauth/token"}
    assert (
        oauth._pick_endpoint(ok, "token_endpoint", base, same_origin=True) == ok["token_endpoint"]
    )


def test_discovery_failure_is_upstream_error(settings: SettingsWrapper) -> None:
    settings.SWIGGY_MCP_BASE = "http://127.0.0.1:9"  # nothing listens here
    with pytest.raises(SwiggyUpstreamError):
        oauth.discover()


def test_discovery_non_json_is_upstream_error(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))

    monkeypatch.setattr(oauth, "http_client", broken)
    with pytest.raises(SwiggyUpstreamError):
        oauth.discover()


# ------------------------------------------------------------------------- DCR
def test_dcr_happens_once(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    oauth.start_authorization(user, None)
    oauth.start_authorization(user, "/rooms/new")
    assert fake.count("register") == 1
    client = SwiggyOAuthClient.objects.get()
    assert client.issuer == fake.base
    assert client.redirect_uri == "http://localhost:8000/api/v1/auth/swiggy/callback"
    assert client.client_secret_ct is None


@pytest.mark.django_db(transaction=True)
def test_concurrent_first_registration_registers_once(fake: Fake) -> None:
    barrier = threading.Barrier(3)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait(timeout=10)
            oauth.get_or_register_client()
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    assert fake.count("register") == 1
    assert SwiggyOAuthClient.objects.count() == 1


def test_dcr_failure_is_upstream_error(fake: Fake) -> None:
    fake.state.arm("register", "server_error")
    with pytest.raises(SwiggyUpstreamError):
        oauth.get_or_register_client()
    assert SwiggyOAuthClient.objects.count() == 0


def test_dcr_stores_client_secret_encrypted(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oauth, "_register", lambda meta, uri: ("cid", "very-secret"))
    client = oauth.get_or_register_client()
    assert client.client_secret_ct is not None
    assert b"very-secret" not in bytes(client.client_secret_ct)
    assert vault.decrypt(client.client_secret_ct) == "very-secret"


def test_dcr_response_without_client_id_fails(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    def weird() -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(201, json={"x": 1}))
        )

    oauth.discover()  # cache metadata via the real fake first
    monkeypatch.setattr(oauth, "http_client", weird)
    with pytest.raises(SwiggyUpstreamError):
        oauth.get_or_register_client()


# ------------------------------------------------------------------------- authorize / PKCE
def test_authorize_url_and_server_side_state(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, expires_at = oauth.start_authorization(user, "/rooms/abc_1")
    assert url.startswith(f"{fake.base}/auth/authorize?")
    q = _query(url)
    client = SwiggyOAuthClient.objects.get()
    assert q["response_type"] == "code"
    assert q["client_id"] == client.client_id
    assert q["redirect_uri"] == "http://localhost:8000/api/v1/auth/swiggy/callback"
    assert q["code_challenge_method"] == "S256"
    assert q["scope"] == "mcp:tools mcp:resources mcp:prompts"
    row = OAuthState.objects.get()
    assert row.state_hash == hash_state(q["state"])
    assert q["state"] not in row.state_hash
    verifier = vault.decrypt(row.code_verifier_ct)
    assert len(verifier) == 64
    digest = hashlib.sha256(verifier.encode()).digest()
    assert q["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert row.return_to == "/rooms/abc_1"
    assert timedelta(minutes=9) < expires_at - timezone.now() <= timedelta(minutes=10)
    assert row.user_id == user.pk


@pytest.mark.parametrize(
    "bad",
    ["//evil.com", "https://evil.com", "evil", "/a/../b", "/x?y=1", "/\\evil", "/" + "a" * 201],
)
def test_return_to_must_be_relative_app_path(bad: str) -> None:
    with pytest.raises(ValueError, match="relative app path"):
        oauth.valid_return_to(bad)


@pytest.mark.parametrize("good", [None, "", "/", "/profile", "/rooms/a-b_c/9", "/" + "a" * 200])
def test_return_to_accepts_app_paths(good: str | None) -> None:
    assert oauth.valid_return_to(good).startswith("/")


def test_pkce_pair_unique_and_s256() -> None:
    v1, c1 = oauth.pkce_pair()
    v2, c2 = oauth.pkce_pair()
    assert v1 != v2
    assert c1 != c2
    assert len(v1) == 64
    assert set(v1) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


# ------------------------------------------------------------------------- callback
def test_callback_exchanges_and_stores_encrypted_tokens(
    fake: Fake, make_user: Callable[[str], User]
) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, "/rooms")
    q = authorize(url)
    before = timezone.now()
    assert (
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None) == "/rooms"
    )
    conn = _conn(user)
    assert conn.status == ConnectionStatus.ACTIVE
    access = vault.decrypt(conn.access_token_ct)  # type: ignore[arg-type]
    assert fake.state.access_ok(access)
    assert access.encode() not in bytes(conn.access_token_ct)  # type: ignore[arg-type]
    assert conn.refresh_token_ct is not None
    assert conn.scope == "mcp:tools mcp:resources mcp:prompts"
    assert conn.expires_at is not None
    assert (conn.expires_at - before).total_seconds() == pytest.approx(432000, abs=5)
    assert OAuthState.objects.get().consumed_at is not None
    assert AuditEvent.objects.filter(event="oauth.connect", status="ok").count() == 1


def test_state_is_single_use(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    q = connect(user)
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.STATE_INVALID


def test_state_bound_to_user(fake: Fake, make_user: Callable[[str], User]) -> None:
    alice, mallory = make_user("alice"), make_user("mallory")
    url, _ = oauth.start_authorization(alice, None)
    q = authorize(url)
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(mallory, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.STATE_INVALID
    assert OAuthState.objects.get().consumed_at is None  # Alice can still finish
    oauth.complete_authorization(alice, code=q["code"], state=q["state"], error=None)
    assert not SwiggyConnection.objects.filter(user=mallory).exists()


def test_state_expiry(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    OAuthState.objects.update(
        created_at=timezone.now() - timedelta(minutes=11),
        expires_at=timezone.now() - timedelta(seconds=1),
    )
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.STATE_EXPIRED
    assert fake.count("token_code") == 0
    assert AuditEvent.objects.filter(event="oauth.connect", status="error").count() == 1


@pytest.mark.parametrize(
    ("state", "error", "code", "reason"),
    [
        (None, None, "c", Reason.STATE_INVALID),
        (None, "access_denied", None, Reason.ACCESS_DENIED),
        ("unknown-state", None, "c", Reason.STATE_INVALID),
    ],
)
def test_callback_parameter_failures(
    fake: Fake,
    make_user: Callable[[str], User],
    state: str | None,
    error: str | None,
    code: str | None,
    reason: Reason,
) -> None:
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(make_user("a"), code=code, state=state, error=error)
    assert info.value.reason is reason


def test_access_denied_consumes_state(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url + "&fake_deny=1")
    assert q["error"] == "access_denied"
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=None, state=q["state"], error=q["error"])
    assert info.value.reason is Reason.ACCESS_DENIED
    assert OAuthState.objects.get().consumed_at is not None


def test_missing_code_is_exchange_failed(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=None, state=q["state"], error=None)
    assert info.value.reason is Reason.EXCHANGE_FAILED


def test_exchange_4xx_and_5xx(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code="wrong-code", state=q["state"], error=None)
    assert info.value.reason is Reason.EXCHANGE_FAILED
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    fake.state.arm("token", "server_error")
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.UPSTREAM_UNAVAILABLE
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    fake.state.arm("token", "bad_json")
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.EXCHANGE_FAILED
    assert not SwiggyConnection.objects.exists()


def test_tampered_verifier_is_state_invalid(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    url, _ = oauth.start_authorization(user, None)
    q = authorize(url)
    OAuthState.objects.update(code_verifier_ct=Fernet(Fernet.generate_key()).encrypt(b"x"))
    with pytest.raises(oauth.CallbackError) as info:
        oauth.complete_authorization(user, code=q["code"], state=q["state"], error=None)
    assert info.value.reason is Reason.STATE_INVALID


def test_missing_expires_in_treated_as_expired(
    fake: Fake, make_user: Callable[[str], User]
) -> None:
    user = make_user("a")
    fake.state.arm("token", "no_expires_in")
    connect(user)
    conn = _conn(user)
    assert conn.expires_at is not None
    assert conn.expires_at <= timezone.now()
    grant = oauth.access_token_for(user.pk)  # refreshes immediately
    assert fake.count("token_refresh") == 1
    assert grant.access_token == vault.decrypt(_conn(user).access_token_ct)  # type: ignore[arg-type]


def test_reconnect_replaces_tokens(fake: Fake, connected_user: User) -> None:
    old = _conn(connected_user).access_token_ct
    connect(connected_user)
    assert SwiggyConnection.objects.filter(user=connected_user).count() == 1
    assert _conn(connected_user).access_token_ct != old


def test_parse_tokens_edge_cases() -> None:
    parsed = oauth._parse_tokens(
        {"access_token": "a", "expires_in": "60", "scope": "", "user_id": 7}
    )
    assert (parsed.expires_in, parsed.scope, parsed.swiggy_user_id) == (60, None, "7")
    assert oauth._parse_tokens({"access_token": "a", "expires_in": True}).expires_in is None
    assert oauth._parse_tokens({"access_token": "a", "expires_in": -5}).expires_in is None
    bad_inputs: tuple[Any, ...] = (None, [], {"access_token": ""})
    for bad in bad_inputs:
        with pytest.raises(ValueError, match=r"token response|access_token"):
            oauth._parse_tokens(bad)


def test_swiggy_user_id_is_only_stored_hashed(
    fake: Fake, make_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user("a")
    client = oauth.get_or_register_client()
    tokens = oauth.TokenSet("acc", "ref", 3600, "mcp:tools", "swiggy-user-42")
    conn = oauth.store_tokens(user, client, tokens)
    assert len(conn.swiggy_user_hash) == 64
    assert "42" not in conn.swiggy_user_hash


# ------------------------------------------------------------------------- refresh
def _expire_soon(user: User, seconds: int) -> None:
    SwiggyConnection.objects.filter(user=user).update(
        expires_at=timezone.now() + timedelta(seconds=seconds)
    )


def test_no_refresh_when_more_than_60s_left(fake: Fake, connected_user: User) -> None:
    _expire_soon(connected_user, 61)
    oauth.access_token_for(connected_user.pk)
    assert fake.count("token_refresh") == 0


def test_refresh_at_60s_rotates_both_tokens(fake: Fake, connected_user: User) -> None:
    conn = _conn(connected_user)
    old_access = vault.decrypt(conn.access_token_ct)  # type: ignore[arg-type]
    old_refresh = vault.decrypt(conn.refresh_token_ct)  # type: ignore[arg-type]
    _expire_soon(connected_user, 60)
    grant = oauth.access_token_for(connected_user.pk)
    assert fake.count("token_refresh") == 1
    conn = _conn(connected_user)
    new_refresh = vault.decrypt(conn.refresh_token_ct)  # type: ignore[arg-type]
    assert grant.access_token != old_access
    assert new_refresh != old_refresh
    assert fake.state.refresh_grant(old_refresh) is None  # old refresh token is dead upstream
    assert conn.last_refreshed_at is not None
    assert conn.expires_at is not None
    assert (conn.expires_at - timezone.now()).days == 29  # 30-day refresh lifetime from response
    assert conn.scope == "mcp:tools mcp:resources mcp:prompts"  # kept when refresh omits scope
    assert AuditEvent.objects.filter(event="oauth.refresh", status="ok").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_refresh_one_wins(fake: Fake, connected_user: User) -> None:
    _expire_soon(connected_user, 10)
    conn_id = _conn(connected_user).pk
    barrier = threading.Barrier(4)
    tokens: list[str] = []
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait(timeout=10)
            tokens.append(oauth.refresh_connection(conn_id))
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    assert fake.count("token_refresh") == 1
    assert len(set(tokens)) == 1
    assert tokens[0] == vault.decrypt(_conn(connected_user).access_token_ct)  # type: ignore[arg-type]


def test_forced_refresh_skips_if_token_already_replaced(fake: Fake, connected_user: User) -> None:
    current = vault.decrypt(_conn(connected_user).access_token_ct)  # type: ignore[arg-type]
    assert oauth.refresh_connection(_conn(connected_user).pk, stale_access_token="older") == current
    assert fake.count("token_refresh") == 0
    fresh = oauth.refresh_connection(_conn(connected_user).pk, stale_access_token=current)
    assert fresh != current
    assert fake.count("token_refresh") == 1


def test_invalid_grant_revokes_and_requires_reauth(fake: Fake, connected_user: User) -> None:
    _expire_soon(connected_user, 5)
    fake.state.arm("token", "invalid_grant")
    with pytest.raises(SwiggyReauthRequired):
        oauth.access_token_for(connected_user.pk)
    conn = _conn(connected_user)
    assert conn.status == ConnectionStatus.REVOKED
    assert conn.revoked_reason == RevokedReason.INVALID_GRANT
    assert conn.access_token_ct is None
    assert conn.refresh_token_ct is None
    assert fake.count("token_error") == 1  # no retry
    assert AuditEvent.objects.filter(event="oauth.refresh", status="error").count() == 1
    with pytest.raises(SwiggyNotConnected):
        oauth.access_token_for(connected_user.pk)


def test_refresh_5xx_retries_once_with_backoff(fake: Fake, connected_user: User) -> None:
    _expire_soon(connected_user, 5)
    fake.state.arm("token", "server_error", times=1)
    slept: list[float] = []
    token = oauth.refresh_connection(_conn(connected_user).pk, sleep=slept.append)
    assert token
    assert len(slept) == 1
    assert 0.35 <= slept[0] <= 0.65


def test_refresh_5xx_exhausted_keeps_connection(fake: Fake, connected_user: User) -> None:
    _expire_soon(connected_user, 5)
    fake.state.arm("token", "server_error", times=10)
    slept: list[float] = []
    with pytest.raises(SwiggyUpstreamError):
        oauth.refresh_connection(_conn(connected_user).pk, sleep=slept.append)
    assert len(slept) == oauth.REFRESH_MAX_ATTEMPTS - 1
    assert fake.count("token_error") == oauth.REFRESH_MAX_ATTEMPTS
    assert _conn(connected_user).status == ConnectionStatus.ACTIVE


def test_refresh_total_time_stays_below_the_per_call_timeout() -> None:
    """Under the row lock the refresh must end well before the 10 s outer timeout."""
    # Each POST is capped at min(2.5 s, remaining budget) and a retry only starts if it fits,
    # so the refresh can never outlive the budget, which leaves headroom under the 10 s timeout.
    assert oauth.REFRESH_HTTP_TIMEOUT_SECONDS < oauth.REFRESH_BUDGET_SECONDS
    assert oauth.REFRESH_BUDGET_SECONDS + 2 <= PER_CALL_TIMEOUT_SECONDS


def test_refresh_skips_retry_when_budget_is_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    timeouts: list[float] = []

    def slow(endpoint: str, body: dict[str, str], *, timeout: float) -> oauth.TokenSet:
        timeouts.append(timeout)
        now[0] += 4.0  # a slow 5xx eats most of the budget
        raise oauth._TokenEndpointError(502, None)

    monkeypatch.setattr(oauth, "_post_token", slow)
    slept: list[float] = []
    with pytest.raises(SwiggyUpstreamError):
        oauth._refresh_grant(
            "http://127.0.0.1/auth/token",
            "rt",
            "cid",
            sleep=slept.append,
            clock=lambda: now[0],
            rng=random.Random(1),
        )
    assert slept == []
    assert timeouts == [oauth.REFRESH_HTTP_TIMEOUT_SECONDS]


def test_refresh_429_with_long_retry_after_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    def limited(endpoint: str, body: dict[str, str], *, timeout: float) -> oauth.TokenSet:
        raise oauth._TokenEndpointError(429, None, None)  # default Retry-After 30 s

    monkeypatch.setattr(oauth, "_post_token", limited)
    slept: list[float] = []
    with pytest.raises(SwiggyRateLimited):
        oauth._refresh_grant(
            "http://127.0.0.1/auth/token",
            "rt",
            "cid",
            sleep=slept.append,
            clock=lambda: 0.0,
            rng=random.Random(1),
        )
    assert slept == []


def test_refresh_sends_client_id(
    fake: Fake, connected_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _expire_soon(connected_user, 5)
    bodies: list[dict[str, str]] = []
    real_post = oauth._post_token

    def spy(endpoint: str, body: dict[str, str], *, timeout: float) -> oauth.TokenSet:
        bodies.append(dict(body))
        return real_post(endpoint, body, timeout=timeout)

    monkeypatch.setattr(oauth, "_post_token", spy)
    oauth.refresh_connection(_conn(connected_user).pk)
    assert bodies[0]["grant_type"] == "refresh_token"
    assert bodies[0]["client_id"] == _conn(connected_user).oauth_client.client_id


def test_refresh_429_honours_retry_after(
    fake: Fake, connected_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _expire_soon(connected_user, 5)
    calls = 0
    real_post = oauth._post_token

    def flaky(endpoint: str, body: dict[str, str], *, timeout: float) -> oauth.TokenSet:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise oauth._TokenEndpointError(429, None, "3")
        return real_post(endpoint, body, timeout=timeout)

    monkeypatch.setattr(oauth, "_post_token", flaky)
    slept: list[float] = []
    oauth.refresh_connection(_conn(connected_user).pk, sleep=slept.append)
    assert slept == [3.0]


def test_missing_refresh_token_requires_reauth(fake: Fake, connected_user: User) -> None:
    SwiggyConnection.objects.filter(user=connected_user).update(
        refresh_token_ct=None, expires_at=timezone.now()
    )
    with pytest.raises(SwiggyReauthRequired):
        oauth.access_token_for(connected_user.pk)
    assert _conn(connected_user).revoked_reason == RevokedReason.INVALID_GRANT


def test_decrypt_failure_revokes(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    settings.FERNET_KEYS = [Fernet.generate_key().decode()]  # key lost
    with pytest.raises(SwiggyReauthRequired):
        oauth.access_token_for(connected_user.pk)
    assert _conn(connected_user).revoked_reason == RevokedReason.DECRYPT_FAILED


def test_decrypt_failure_during_refresh_revokes(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    _expire_soon(connected_user, 5)
    settings.FERNET_KEYS = [Fernet.generate_key().decode()]
    with pytest.raises(SwiggyReauthRequired):
        oauth.access_token_for(connected_user.pk)
    assert _conn(connected_user).revoked_reason == RevokedReason.DECRYPT_FAILED


def test_not_connected(make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    with pytest.raises(SwiggyNotConnected):
        oauth.access_token_for(user.pk)
    with pytest.raises(SwiggyNotConnected):
        oauth.refresh_connection("00000000-0000-0000-0000-000000000000")


# ------------------------------------------------------------------------- logout / purge
def test_disconnect_logs_out_upstream_and_wipes(fake: Fake, connected_user: User) -> None:
    access = vault.decrypt(_conn(connected_user).access_token_ct)  # type: ignore[arg-type]
    assert oauth.disconnect(connected_user) is True
    assert not fake.state.access_ok(access)
    conn = _conn(connected_user)
    assert conn.status == ConnectionStatus.REVOKED
    assert conn.revoked_reason == RevokedReason.USER_DISCONNECT
    assert conn.access_token_ct is None
    assert conn.refresh_token_ct is None
    assert oauth.disconnect(connected_user) is False  # idempotent, no upstream call
    assert fake.count("logout") == 1
    event = AuditEvent.objects.get(event="oauth.logout")
    assert event.status == "ok"
    assert event.hashed_user


def test_disconnect_upstream_failure_still_wipes(fake: Fake, connected_user: User) -> None:
    fake.state.arm("logout", "server_error")
    assert oauth.disconnect(connected_user) is False
    assert _conn(connected_user).status == ConnectionStatus.REVOKED
    assert AuditEvent.objects.get(event="oauth.logout").status == "error"


def test_disconnect_with_unreadable_token_skips_upstream(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    settings.FERNET_KEYS = [Fernet.generate_key().decode()]
    assert oauth.disconnect(connected_user) is False
    assert fake.count("logout") == 0
    assert _conn(connected_user).status == ConnectionStatus.REVOKED


def test_disconnect_when_upstream_down(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    oauth.clear_discovery_cache()
    settings.SWIGGY_MCP_BASE = "http://127.0.0.1:9"
    assert oauth.disconnect(connected_user) is False
    assert _conn(connected_user).status == ConnectionStatus.REVOKED


def test_disconnect_without_connection(make_user: Callable[[str], User]) -> None:
    assert oauth.disconnect(make_user("a")) is False


def test_account_deletion_audit_is_anonymous(fake: Fake, connected_user: User) -> None:
    oauth.disconnect(connected_user, RevokedReason.ACCOUNT_DELETED)
    assert _conn(connected_user).revoked_reason == RevokedReason.ACCOUNT_DELETED
    assert AuditEvent.objects.get(event="oauth.logout").hashed_user == ""


def test_purge_expired_states(fake: Fake, make_user: Callable[[str], User]) -> None:
    user = make_user("a")
    oauth.start_authorization(user, None)
    oauth.start_authorization(user, None)
    old = timezone.now() - timedelta(days=2)
    first: Any = OAuthState.objects.order_by("created_at").first()
    OAuthState.objects.filter(pk=first.pk).update(
        created_at=old - timedelta(minutes=10), expires_at=old
    )
    assert oauth.purge_expired_states() == 1
    assert OAuthState.objects.count() == 1


@pytest.mark.django_db(transaction=True)
async def test_run_sync_uses_worker_thread_and_closes_connections() -> None:
    main = threading.get_ident()

    def work() -> tuple[int, int]:
        return threading.get_ident(), SwiggyConnection.objects.count()

    ident, count = await oauth.run_sync(work)
    assert ident != main
    assert count == 0
