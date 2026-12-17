"""Swiggy OAuth 2.1 + PKCE with dynamic client registration (ADR 0004). Backend only.

All functions here are synchronous (sync httpx + Django ORM) so a row lock and the HTTP call share
one DB transaction. Async callers go through `run_sync`, which uses a worker thread and closes that
thread's DB connections afterwards.

Never log or return tokens, codes, verifiers, state values or client secrets.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar
from urllib.parse import urlencode, urlsplit

import httpx
import structlog
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, connections, transaction
from django.utils import timezone

from core.models import AuditStatus
from core.services.audit import record as audit_record
from swiggy import registry, retry, vault
from swiggy.errors import (
    SwiggyError,
    SwiggyNotConnected,
    SwiggyRateLimited,
    SwiggyReauthRequired,
    SwiggyUpstreamError,
    parse_retry_after,
)
from swiggy.hashing import hash_state, hash_user_id, hmac_hex
from swiggy.models import (
    ConnectionStatus,
    OAuthState,
    RevokedReason,
    SwiggyConnection,
    SwiggyOAuthClient,
)

if TYPE_CHECKING:
    from collections.abc import Callable

logger = structlog.get_logger("swiggy.oauth")

P = ParamSpec("P")
R = TypeVar("R")

LIVE_BASE = "https://mcp.swiggy.com"
FAKE_HOSTS = frozenset({"localhost", "127.0.0.1", "fake-mcp"})
DISCOVERY_PATH = "/.well-known/oauth-authorization-server"
FALLBACK_PATHS = {
    "authorization_endpoint": "/auth/authorize",
    "token_endpoint": "/auth/token",
    "registration_endpoint": "/auth/register",
}
LOGOUT_PATH = "/auth/logout"
CLIENT_NAME = "Campus Drop by INNOVENTORS"
DISCOVERY_TTL_SECONDS = 3600.0
HTTP_TIMEOUT_SECONDS = 10.0
# The refresh runs inside a row lock and inside the caller's 10 s per-call timeout, which cancels
# the coroutine but not the worker thread. Keep the whole refresh well below that timeout so a
# Swiggy 5xx cannot pile up locks and pooler connections: 2 attempts, 2.5 s each, 6 s in total.
REFRESH_MAX_ATTEMPTS = 2
REFRESH_HTTP_TIMEOUT_SECONDS = 2.5
REFRESH_BUDGET_SECONDS = 6.0
STATE_TTL = timedelta(minutes=10)
REFRESH_SKEW = timedelta(seconds=60)
# Contract: ^/(?!/)[A-Za-z0-9/_-]{0,200}$, written without look-ahead for pydantic-core.
RETURN_TO_RE = re.compile(r"^/(?:[A-Za-z0-9_-][A-Za-z0-9/_-]{0,199})?$")
DEFAULT_RETURN_TO = "/profile"


# ---------------------------------------------------------------------------------- plumbing
async def run_sync[**P, R](fn: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
    """Run blocking ORM/HTTP work in a worker thread; close that thread's DB connections after."""

    def _call() -> R:
        try:
            return fn(*args, **kwargs)
        finally:
            connections.close_all()

    return await sync_to_async(_call, thread_sensitive=False)()


def http_client(timeout: float = HTTP_TIMEOUT_SECONDS) -> httpx.Client:
    """Sync client for the OAuth endpoints. Redirects are never followed."""
    return httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        headers={"Accept": "application/json", "User-Agent": "campus-drop-api"},
    )


def mcp_base() -> str:
    """SWIGGY_MCP_BASE after the fake/live parity check (ADR 0005 §6)."""
    base = str(settings.SWIGGY_MCP_BASE).rstrip("/")
    mode = settings.MCP_MODE
    if mode == "live":
        if base != LIVE_BASE:
            raise ImproperlyConfigured(
                "MCP_MODE=live requires SWIGGY_MCP_BASE=https://mcp.swiggy.com"
            )
    elif mode == "fake":
        parts = urlsplit(base)
        if parts.scheme not in {"http", "https"} or parts.hostname not in FAKE_HOSTS:
            raise ImproperlyConfigured("MCP_MODE=fake requires a local SWIGGY_MCP_BASE.")
    else:
        raise ImproperlyConfigured("MCP_MODE must be 'fake' or 'live'.")
    return base


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    return parts.scheme, (parts.hostname or ""), parts.port


def _audit(event: str, *, ok: bool, user: Any = None, error_class: str = "", ms: int = 0) -> None:
    try:
        audit_record(
            event,
            status=AuditStatus.OK if ok else AuditStatus.ERROR,
            user=user,
            error_class=error_class,
            duration_ms=ms,
        )
    except Exception as exc:  # audit must never break the OAuth flow
        logger.warning("swiggy.audit_failed", error_class=type(exc).__name__)


def _ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


# ---------------------------------------------------------------------------------- discovery
@dataclass(frozen=True)
class AuthServerMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str
    logout_endpoint: str


_discovery_cache: dict[str, tuple[float, AuthServerMetadata]] = {}
_discovery_lock = threading.Lock()


def clear_discovery_cache() -> None:
    with _discovery_lock:
        _discovery_cache.clear()


def _pick_endpoint(meta: dict[str, Any], key: str, base: str, *, same_origin: bool) -> str:
    """Endpoint from metadata, or the documented path. Endpoints that receive secrets must be on
    the MCP base origin; live also requires https everywhere."""
    fallback = f"{base}{FALLBACK_PATHS[key]}"
    value = meta.get(key)
    if not isinstance(value, str) or not value:
        return fallback
    scheme = urlsplit(value).scheme
    if scheme not in {"http", "https"} or (settings.MCP_MODE == "live" and scheme != "https"):
        return fallback
    if same_origin and _origin(value) != _origin(base):
        return fallback
    return value


def discover(*, clock: Callable[[], float] = time.monotonic) -> AuthServerMetadata:
    """RFC 8414 metadata, cached in process for 1 h."""
    base = mcp_base()
    with _discovery_lock:
        hit = _discovery_cache.get(base)
        if hit and hit[0] > clock():
            return hit[1]
    try:
        with http_client() as client:
            response = client.get(f"{base}{DISCOVERY_PATH}")
        data = response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("swiggy.discovery_failed", error_class=type(exc).__name__)
        raise SwiggyUpstreamError() from exc
    if not isinstance(data, dict):
        logger.warning("swiggy.discovery_failed", status=response.status_code)
        raise SwiggyUpstreamError()
    issuer = data.get("issuer") if isinstance(data.get("issuer"), str) else None
    meta = AuthServerMetadata(
        issuer=(issuer or base).rstrip("/"),
        authorization_endpoint=_pick_endpoint(
            data, "authorization_endpoint", base, same_origin=False
        ),
        token_endpoint=_pick_endpoint(data, "token_endpoint", base, same_origin=True),
        registration_endpoint=_pick_endpoint(data, "registration_endpoint", base, same_origin=True),
        logout_endpoint=f"{base}{LOGOUT_PATH}",
    )
    with _discovery_lock:
        _discovery_cache[base] = (clock() + DISCOVERY_TTL_SECONDS, meta)
    return meta


# ---------------------------------------------------------------------------------- DCR
def _register(meta: AuthServerMetadata, redirect_uri: str) -> tuple[str, str | None]:
    body = {
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "client_name": CLIENT_NAME,
    }
    try:
        with http_client() as client:
            response = client.post(meta.registration_endpoint, json=body)
        data = response.json() if response.status_code in (200, 201) else None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("swiggy.dcr_failed", error_class=type(exc).__name__)
        raise SwiggyUpstreamError() from exc
    client_id = data.get("client_id") if isinstance(data, dict) else None
    if not isinstance(client_id, str) or not client_id:
        logger.warning("swiggy.dcr_failed", status=response.status_code)
        raise SwiggyUpstreamError()
    secret = data.get("client_secret") if isinstance(data, dict) else None
    return client_id, secret if isinstance(secret, str) and secret else None


def get_or_register_client() -> SwiggyOAuthClient:
    """The client for (issuer, redirect_uri), registering once per environment (DCR)."""
    meta = discover()
    redirect_uri = str(settings.SWIGGY_OAUTH_REDIRECT_URI)
    lookup = {"issuer": meta.issuer, "redirect_uri": redirect_uri}
    existing = SwiggyOAuthClient.objects.filter(**lookup).first()
    if existing is not None:
        return existing
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    [f"swiggy-dcr|{meta.issuer}|{redirect_uri}"],
                )
        existing = SwiggyOAuthClient.objects.filter(**lookup).first()
        if existing is not None:
            return existing
        start = time.monotonic()
        client_id, secret = _register(meta, redirect_uri)
        logger.info("swiggy.dcr_registered", duration_ms=_ms(start), status="ok")
        return SwiggyOAuthClient.objects.create(
            **lookup,
            client_id=client_id,
            client_secret_ct=vault.encrypt(secret) if secret else None,
            registered_at=timezone.now(),
        )


# ---------------------------------------------------------------------------------- authorize
def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge): 64 URL-safe chars and BASE64URL(SHA256(verifier))."""
    verifier = secrets.token_urlsafe(48)  # 48 bytes → 64 chars
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def valid_return_to(value: str | None) -> str:
    if value is None or value == "":
        return DEFAULT_RETURN_TO
    if not RETURN_TO_RE.fullmatch(value):
        raise ValueError("return_to must be a relative app path")
    return value


def build_authorize_url(
    meta: AuthServerMetadata, client_id: str, state: str, challenge: str
) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": settings.SWIGGY_OAUTH_REDIRECT_URI,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "scope": settings.SWIGGY_OAUTH_SCOPES,
        }
    )
    return f"{meta.authorization_endpoint}?{query}"


def start_authorization(user: Any, return_to: str | None) -> tuple[str, datetime]:
    """Create an OAuthState bound to `user` and return (authorize_url, state expiry)."""
    target = valid_return_to(return_to)
    client = get_or_register_client()
    meta = discover()
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(32)
    now = timezone.now()
    expires_at = now + STATE_TTL
    OAuthState.objects.create(
        user=user,
        oauth_client=client,
        state_hash=hash_state(state),
        code_verifier_ct=vault.encrypt(verifier),
        redirect_uri=settings.SWIGGY_OAUTH_REDIRECT_URI,
        return_to=target,
        expires_at=expires_at,
        created_at=now,
    )
    return build_authorize_url(meta, client.client_id, state, challenge), expires_at


# ---------------------------------------------------------------------------------- callback
class CallbackReason(StrEnum):
    ACCESS_DENIED = "access_denied"
    STATE_INVALID = "state_invalid"
    STATE_EXPIRED = "state_expired"
    EXCHANGE_FAILED = "exchange_failed"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    NOT_SIGNED_IN = "not_signed_in"


class CallbackError(Exception):
    def __init__(self, reason: CallbackReason) -> None:
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_in: int | None
    scope: str | None
    swiggy_user_id: str | None


class _TokenEndpointError(Exception):
    def __init__(self, status: int | None, error: str | None, retry_after: str | None = None):
        self.status = status
        self.error = error
        self.retry_after = retry_after
        super().__init__(f"token endpoint {status}")


def _parse_tokens(data: Any) -> TokenSet:
    if not isinstance(data, dict):
        raise ValueError("token response is not an object")
    access = data.get("access_token")
    if not isinstance(access, str) or not access:
        raise ValueError("access_token missing")
    refresh = data.get("refresh_token")
    expires_in = data.get("expires_in")
    if isinstance(expires_in, str) and expires_in.isdigit():
        expires_in = int(expires_in)
    if isinstance(expires_in, bool) or not isinstance(expires_in, int) or expires_in <= 0:
        expires_in = None
    scope = data.get("scope")
    user_id = data.get("user_id")
    return TokenSet(
        access_token=access,
        refresh_token=refresh if isinstance(refresh, str) and refresh else None,
        expires_in=expires_in,
        scope=scope if isinstance(scope, str) and scope else None,
        swiggy_user_id=str(user_id) if isinstance(user_id, str | int) and user_id else None,
    )


def _post_token(
    endpoint: str, body: dict[str, str], *, timeout: float = HTTP_TIMEOUT_SECONDS
) -> TokenSet:
    """POST a JSON body to the token endpoint. Raises _TokenEndpointError or ValueError."""
    try:
        with http_client(timeout) as client:
            response = client.post(endpoint, json=body)
    except httpx.HTTPError as exc:
        raise _TokenEndpointError(None, None) from exc
    if response.status_code != 200:
        error = None
        try:
            payload = response.json()
            error = payload.get("error") if isinstance(payload, dict) else None
        except ValueError:
            pass
        raise _TokenEndpointError(
            response.status_code,
            error if isinstance(error, str) else None,
            response.headers.get("retry-after"),
        )
    try:
        return _parse_tokens(response.json())
    except ValueError as exc:
        raise _TokenEndpointError(200, "invalid_response") from exc


def exchange_code(
    client: SwiggyOAuthClient, code: str, verifier: str, redirect_uri: str
) -> TokenSet:
    meta = discover()
    body = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        # Not in the live examples; OAuth 2.1 public clients send it. Confirm against live.
        "client_id": client.client_id,
    }
    try:
        return _post_token(meta.token_endpoint, body)
    except _TokenEndpointError as exc:
        if (exc.status is not None and 400 <= exc.status < 500) or exc.status == 200:
            raise CallbackError(CallbackReason.EXCHANGE_FAILED) from exc
        raise CallbackError(CallbackReason.UPSTREAM_UNAVAILABLE) from exc


def _expiry(now: datetime, expires_in: int | None) -> datetime:
    """Missing expires_in → treat as expiring now (refresh on next use). ADR 0004 §6."""
    return now + timedelta(seconds=expires_in) if expires_in else now


def store_tokens(user: Any, client: SwiggyOAuthClient, tokens: TokenSet) -> SwiggyConnection:
    now = timezone.now()
    conn, _ = SwiggyConnection.objects.update_or_create(
        user=user,
        defaults={
            "oauth_client": client,
            "status": ConnectionStatus.ACTIVE,
            "access_token_ct": vault.encrypt(tokens.access_token),
            "refresh_token_ct": vault.encrypt(tokens.refresh_token)
            if tokens.refresh_token
            else None,
            "scope": (tokens.scope or "")[:255],
            "expires_at": _expiry(now, tokens.expires_in),
            "connected_at": now,
            "last_refreshed_at": None,
            "swiggy_user_hash": hmac_hex(f"swiggy-user:{tokens.swiggy_user_id}")
            if tokens.swiggy_user_id
            else "",
            "revoked_at": None,
            "revoked_reason": "",
        },
    )
    registry.invalidate_connection(conn.pk)
    return conn


def complete_authorization(
    user: Any, *, code: str | None, state: str | None, error: str | None
) -> str:
    """Validate state, exchange the code and store tokens. Returns the stored return_to.

    Raises CallbackError(reason). The state is consumed before the exchange (single use).
    """
    start = time.monotonic()
    if not state:
        raise CallbackError(CallbackReason.ACCESS_DENIED if error else CallbackReason.STATE_INVALID)
    failure: CallbackReason | None = None
    verifier = ""
    with transaction.atomic():
        row = (
            OAuthState.objects.select_for_update()
            .select_related("oauth_client")
            .filter(state_hash=hash_state(state))
            .first()
        )
        if row is None or row.user_id != user.pk or row.consumed_at is not None:
            failure = CallbackReason.STATE_INVALID
        else:
            now = timezone.now()
            row.consumed_at = now
            row.save(update_fields=["consumed_at"])
            if row.expires_at <= now:
                failure = CallbackReason.STATE_EXPIRED
            elif error:
                failure = CallbackReason.ACCESS_DENIED
            elif not code:
                failure = CallbackReason.EXCHANGE_FAILED
            else:
                try:
                    verifier = vault.decrypt(row.code_verifier_ct)
                except vault.VaultError:
                    failure = CallbackReason.STATE_INVALID
    if failure is not None or row is None or code is None:
        reason = failure or CallbackReason.STATE_INVALID
        _audit("oauth.connect", ok=False, user=user, error_class=reason.value, ms=_ms(start))
        raise CallbackError(reason)
    try:
        tokens = exchange_code(row.oauth_client, code, verifier, row.redirect_uri)
    except CallbackError as exc:
        _audit("oauth.connect", ok=False, user=user, error_class=exc.reason.value, ms=_ms(start))
        logger.warning("swiggy.oauth_exchange_failed", reason=exc.reason.value)
        raise
    store_tokens(user, row.oauth_client, tokens)
    _audit("oauth.connect", ok=True, user=user, ms=_ms(start))
    logger.info(
        "swiggy.oauth_connected",
        hashed_user=hash_user_id(user.pk),
        duration_ms=_ms(start),
        status="ok",
    )
    return row.return_to


# ---------------------------------------------------------------------------------- refresh
def _revoke_locked(conn: SwiggyConnection, reason: RevokedReason) -> None:
    """Wipe tokens and mark revoked. Caller holds the row lock (or owns the row)."""
    conn.status = ConnectionStatus.REVOKED
    conn.access_token_ct = None
    conn.refresh_token_ct = None
    conn.revoked_at = timezone.now()
    conn.revoked_reason = reason
    conn.save(
        update_fields=[
            "status",
            "access_token_ct",
            "refresh_token_ct",
            "revoked_at",
            "revoked_reason",
            "updated_at",
        ]
    )
    registry.invalidate_connection(conn.pk)


def revoke_connection(connection_id: Any, reason: RevokedReason) -> None:
    """Revoke under a row lock (used after 419 or 401-after-refresh)."""
    with transaction.atomic():
        conn = SwiggyConnection.objects.select_for_update().filter(pk=connection_id).first()
        if conn is not None and conn.is_active:
            _revoke_locked(conn, reason)


def _refresh_grant(
    endpoint: str,
    refresh_token: str,
    client_id: str,
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    rng: retry.Rng,
) -> TokenSet:
    """refresh_token grant, bounded for use under a row lock: at most REFRESH_MAX_ATTEMPTS and
    REFRESH_BUDGET_SECONDS in total (each POST capped at REFRESH_HTTP_TIMEOUT_SECONDS). 5xx, 429
    and transport failures retry only when the delay plus one more POST fits; 4xx → reauth."""
    started = clock()
    attempts = 0
    body = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        # OAuth 2.1 public client; the code exchange sends it too. To verify against live.
        "client_id": client_id,
    }
    while True:
        attempts += 1
        remaining = REFRESH_BUDGET_SECONDS - (clock() - started)
        try:
            return _post_token(
                endpoint, body, timeout=max(0.1, min(REFRESH_HTTP_TIMEOUT_SECONDS, remaining))
            )
        except _TokenEndpointError as exc:
            status = exc.status
            if status is not None and status != 429 and 400 <= status < 500:
                raise SwiggyReauthRequired() from exc
            err: SwiggyError = (
                SwiggyRateLimited(parse_retry_after(exc.retry_after))
                if status == 429
                else SwiggyUpstreamError()
            )
        if attempts >= REFRESH_MAX_ATTEMPTS:
            raise err
        delay = (
            err.retry_after
            if isinstance(err, SwiggyRateLimited)
            else retry.backoff_delay(attempts, rng)
        )
        elapsed = clock() - started
        if elapsed + delay + REFRESH_HTTP_TIMEOUT_SECONDS > REFRESH_BUDGET_SECONDS:
            raise err
        sleep(delay)


def _token_endpoint_for(connection_id: Any) -> str:
    """Discovery happens before the row lock, and not at all for a missing connection."""
    if not SwiggyConnection.objects.filter(pk=connection_id).exists():
        raise SwiggyNotConnected()
    return discover().token_endpoint


def refresh_connection(
    connection_id: Any,
    *,
    stale_access_token: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    rng: retry.Rng | None = None,
) -> str:
    """Refresh under `SELECT … FOR UPDATE` and return a usable access token.

    - Without `stale_access_token`: refresh only if ≤60 s remain (re-checked after the lock).
    - With it (forced after a 401): refresh unless another worker already replaced that token.
    Refresh tokens rotate; the new pair and expiry are written in the same transaction.
    """
    start = time.monotonic()
    failure: SwiggyError | None = None
    user_id: Any = None
    token_endpoint = _token_endpoint_for(connection_id)  # cached; never fetched under the lock
    with transaction.atomic():
        conn = (
            SwiggyConnection.objects.select_for_update()
            .select_related("oauth_client")
            .filter(pk=connection_id)
            .first()
        )
        if conn is None or not conn.is_active or conn.access_token_ct is None:
            raise SwiggyNotConnected()
        user_id = conn.user_id
        try:
            current = vault.decrypt(conn.access_token_ct)
            refresh_token = vault.decrypt(conn.refresh_token_ct) if conn.refresh_token_ct else None
        except vault.VaultError:
            _revoke_locked(conn, RevokedReason.DECRYPT_FAILED)
            failure = SwiggyReauthRequired()
        else:
            now = timezone.now()
            if stale_access_token is None:
                if conn.expires_at is not None and conn.expires_at - now > REFRESH_SKEW:
                    return current
            elif current != stale_access_token:
                return current
            if refresh_token is None:
                _revoke_locked(conn, RevokedReason.INVALID_GRANT)
                failure = SwiggyReauthRequired()
            else:
                try:
                    tokens = _refresh_grant(
                        token_endpoint,
                        refresh_token,
                        conn.oauth_client.client_id,
                        sleep=sleep,
                        clock=clock,
                        rng=rng or secrets.SystemRandom(),
                    )
                except SwiggyReauthRequired as exc:
                    _revoke_locked(conn, RevokedReason.INVALID_GRANT)
                    failure = exc
                else:
                    conn.access_token_ct = vault.encrypt(tokens.access_token)
                    if tokens.refresh_token:
                        conn.refresh_token_ct = vault.encrypt(tokens.refresh_token)
                    if tokens.scope:
                        conn.scope = tokens.scope[:255]
                    conn.expires_at = _expiry(now, tokens.expires_in)
                    conn.last_refreshed_at = now
                    conn.save(
                        update_fields=[
                            "access_token_ct",
                            "refresh_token_ct",
                            "scope",
                            "expires_at",
                            "last_refreshed_at",
                            "updated_at",
                        ]
                    )
                    registry.invalidate_connection(conn.pk)
                    _audit_refresh(user_id, ok=True, start=start)
                    return tokens.access_token
    _audit_refresh(user_id, ok=False, start=start, error=failure)
    raise failure


def _audit_refresh(
    user_id: Any, *, ok: bool, start: float, error: BaseException | None = None
) -> None:
    error_class = type(error).__name__ if error else ""
    hashed = hash_user_id(user_id) if user_id is not None else ""
    try:
        audit_record(
            "oauth.refresh",
            status=AuditStatus.OK if ok else AuditStatus.ERROR,
            hashed_user=hashed,
            error_class=error_class,
            duration_ms=_ms(start),
        )
    except Exception as exc:
        logger.warning("swiggy.audit_failed", error_class=type(exc).__name__)
    logger.info(
        "swiggy.oauth_refresh",
        hashed_user=hashed,
        duration_ms=_ms(start),
        status="ok" if ok else "error",
        error_class=error_class,
    )


@dataclass(frozen=True)
class AccessGrant:
    connection_id: Any
    access_token: str


def access_token_for(user_id: Any) -> AccessGrant:
    """A fresh access token for the user's active connection (refreshing at ≤60 s left)."""
    conn = SwiggyConnection.objects.filter(user_id=user_id).first()
    if conn is None or not conn.is_active or conn.access_token_ct is None:
        raise SwiggyNotConnected()
    if conn.expires_at is not None and conn.expires_at - timezone.now() > REFRESH_SKEW:
        try:
            return AccessGrant(conn.pk, vault.decrypt(conn.access_token_ct))
        except vault.VaultError:
            revoke_connection(conn.pk, RevokedReason.DECRYPT_FAILED)
            raise SwiggyReauthRequired() from None
    return AccessGrant(conn.pk, refresh_connection(conn.pk))


# ---------------------------------------------------------------------------------- logout
def _upstream_logout(access_token: str) -> bool:
    """POST /auth/logout with the Bearer token. Body undocumented: we send `{}`."""
    try:
        meta = discover()
        with http_client() as client:
            response = client.post(
                meta.logout_endpoint,
                json={},
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except (httpx.HTTPError, SwiggyError) as exc:
        logger.warning("swiggy.logout_failed", error_class=type(exc).__name__)
        return False
    return 200 <= response.status_code < 300


def disconnect(user: Any, reason: RevokedReason = RevokedReason.USER_DISCONNECT) -> bool:
    """Best-effort upstream logout, then wipe tokens and mark revoked. Returns upstream_revoked.

    Idempotent: an absent or revoked connection returns False without any upstream call.
    """
    start = time.monotonic()
    conn = SwiggyConnection.objects.filter(user=user).first()
    if conn is None or not conn.is_active:
        return False
    try:
        access = vault.decrypt(conn.access_token_ct) if conn.access_token_ct else None
    except vault.VaultError:
        access = None
    upstream_ok = _upstream_logout(access) if access else False
    revoke_connection(conn.pk, reason)
    anonymous = reason == RevokedReason.ACCOUNT_DELETED
    _audit(
        "oauth.logout",
        ok=upstream_ok,
        user=None if anonymous else user,
        error_class="" if upstream_ok else "UpstreamLogoutFailed",
        ms=_ms(start),
    )
    logger.info(
        "swiggy.oauth_logout",
        hashed_user="" if anonymous else hash_user_id(user.pk),
        duration_ms=_ms(start),
        status="ok" if upstream_ok else "error",
    )
    return upstream_ok


# ---------------------------------------------------------------------------------- retention
def purge_expired_states(older_than: timedelta = timedelta(days=1)) -> int:
    """Delete OAuthState rows that expired more than `older_than` ago (retention: 1 day)."""
    deleted, _ = OAuthState.objects.filter(expires_at__lt=timezone.now() - older_than).delete()
    return deleted
