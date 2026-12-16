"""In-memory state for the fake OAuth server and scenario switches.

Thread-safe because the API test-suite runs the fake server in a background thread and arms
scenarios or expires tokens from the test thread.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from fake_mcp.domain import DOMAIN_SCENARIOS
from fake_mcp.domain.world import Payment, World

ACCESS_TTL_SECONDS = 432_000  # live authorization_code example: 5 days
# Live refresh example: expires_in 2592000 (30 days). The fake mints refreshed access tokens with
# exactly this TTL, so the expires_in it returns is the real lifetime of the token it issued.
REFRESH_EXPIRES_IN = 2_592_000
CODE_TTL_SECONDS = 120  # live: code is single use, 120 s

# Scenario targets: "mcp" applies to tools/list and tools/call, "token" to POST /auth/token.
MCP_SCENARIOS = frozenset(
    {
        "token_expired",
        "session_revoked",
        "forbidden",
        "rate_limited",
        "server_error",
        "bad_request",
        "rpc_unauthenticated",
        "rpc_forbidden",
        "rpc_rate_limited",
        "rpc_internal",
        "tool_error",
        "success_false",
    }
    | DOMAIN_SCENARIOS
)
TOKEN_SCENARIOS = frozenset({"server_error", "invalid_grant", "no_expires_in", "bad_json"})
REGISTER_SCENARIOS = frozenset({"server_error"})
LOGOUT_SCENARIOS = frozenset({"server_error"})
SCENARIOS: dict[str, frozenset[str]] = {
    "mcp": MCP_SCENARIOS,
    "token": TOKEN_SCENARIOS,
    "register": REGISTER_SCENARIOS,
    "logout": LOGOUT_SCENARIOS,
}


def s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass
class RegisteredClient:
    client_id: str
    redirect_uris: list[str]
    client_name: str


@dataclass
class AuthCode:
    client_id: str
    redirect_uri: str
    code_challenge: str
    scope: str
    user_id: str
    expires_at: float
    used: bool = False


@dataclass
class AccessToken:
    user_id: str
    scope: str
    expires_at: float
    revoked: bool = False


@dataclass
class ArmedScenario:
    name: str
    remaining: int
    retry_after: str | None = None
    tool: str | None = None  # only fires on tools/call of this tool; None = any tools/* request
    user: str | None = None  # only fires for this fake user id; None = anyone


@dataclass
class FakeState:
    clock: Callable[[], float] = time.time
    tools_page_size: int | None = None
    clients: dict[str, RegisteredClient] = field(default_factory=dict)
    codes: dict[str, AuthCode] = field(default_factory=dict)
    access: dict[str, AccessToken] = field(default_factory=dict)
    refresh: dict[str, tuple[str, str]] = field(default_factory=dict)  # token -> (user, scope)
    counters: Counter[str] = field(default_factory=Counter)
    armed: dict[str, list[ArmedScenario]] = field(default_factory=dict)
    worlds: dict[str, World] = field(default_factory=dict)  # per fake user id
    polls_to_success: int = 2  # check_payment_status: PENDING this many times, then SUCCESS
    track_step_seconds: float = field(
        default_factory=lambda: float(os.environ.get("FAKE_TRACK_STEP_SECONDS", "15"))
    )
    public_base: str = field(
        default_factory=lambda: os.environ.get(
            "FAKE_PUBLIC_BASE_URL", "http://localhost:8765"
        ).rstrip("/")
    )
    _lock: threading.RLock = field(default_factory=threading.RLock)

    # ------------------------------------------------------------------ scenarios
    def arm(  # noqa: PLR0913 - keyword-only filters
        self,
        target: str,
        name: str,
        *,
        times: int = 1,
        retry_after: str | None = None,
        tool: str | None = None,
        user: str | None = None,
    ) -> None:
        if name not in SCENARIOS.get(target, frozenset()):
            raise ValueError(f"unknown scenario {target}:{name}")
        with self._lock:
            self.armed.setdefault(target, []).append(
                ArmedScenario(name, times, retry_after, tool, user)
            )

    def take(
        self, target: str, tool: str | None = None, *, user: str | None = None
    ) -> ArmedScenario | None:
        """Consume one use of the oldest armed scenario for `target` that matches `tool`
        (the tools/call name, or None for tools/list and non-MCP targets) and `user`."""
        with self._lock:
            queue = self.armed.get(target, [])
            queue[:] = [a for a in queue if a.remaining > 0]
            for armed in queue:
                if armed.user is not None and armed.user != user:
                    continue
                if armed.tool is None or armed.tool == tool:
                    armed.remaining -= 1
                    return armed
            return None

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def world(self, user_id: str) -> World:
        with self._lock:
            return self.worlds.setdefault(user_id, World())

    def find_payment(self, paas_id: str) -> Payment | None:
        """A payment by paasId across all fake users (pay page)."""
        with self._lock:
            for world in self.worlds.values():
                payment = world.payments.get(paas_id)
                if payment is not None:
                    return payment
            return None

    def user_for(self, token: str) -> str | None:
        with self._lock:
            entry = self.access.get(token)
            return entry.user_id if entry else None

    def reset(self) -> None:
        with self._lock:
            self.clients.clear()
            self.codes.clear()
            self.access.clear()
            self.refresh.clear()
            self.counters.clear()
            self.armed.clear()
            self.worlds.clear()
            self.tools_page_size = None
            self.polls_to_success = 2

    # ------------------------------------------------------------------ OAuth
    def register(self, redirect_uris: list[str], client_name: str) -> RegisteredClient:
        with self._lock:
            self.counters["register"] += 1
            client = RegisteredClient(
                client_id=f"fake-client-{secrets.token_hex(8)}",
                redirect_uris=list(redirect_uris),
                client_name=client_name,
            )
            self.clients[client.client_id] = client
            return client

    def issue_code(self, client_id: str, redirect_uri: str, code_challenge: str, scope: str) -> str:
        with self._lock:
            code = f"fake-code-{secrets.token_urlsafe(16)}"
            self.codes[code] = AuthCode(
                client_id=client_id,
                redirect_uri=redirect_uri,
                code_challenge=code_challenge,
                scope=scope,
                user_id=f"fake-user-{len(self.codes) + 1}",
                expires_at=self.clock() + CODE_TTL_SECONDS,
            )
            return code

    def _mint(self, user_id: str, scope: str, ttl: int = ACCESS_TTL_SECONDS) -> str:
        token = f"fake-at-{secrets.token_urlsafe(24)}"
        self.access[token] = AccessToken(user_id, scope, self.clock() + ttl)
        return token

    def exchange_code(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> tuple[str, str, str] | None:
        """Return (access, refresh, scope) or None for invalid_grant."""
        with self._lock:
            self.counters["token_code"] += 1
            entry = self.codes.get(code)
            if (
                entry is None
                or entry.used
                or entry.expires_at < self.clock()
                or entry.redirect_uri != redirect_uri
                or s256(code_verifier) != entry.code_challenge
            ):
                return None
            entry.used = True
            access = self._mint(entry.user_id, entry.scope)
            refresh = f"fake-rt-{secrets.token_urlsafe(24)}"
            self.refresh[refresh] = (entry.user_id, entry.scope)
            return access, refresh, entry.scope

    def refresh_grant(self, refresh_token: str) -> tuple[str, str] | None:
        """Rotate: the old refresh token dies. Live returns refresh == new access token."""
        with self._lock:
            self.counters["token_refresh"] += 1
            owner = self.refresh.pop(refresh_token, None)
            if owner is None:
                return None
            user_id, scope = owner
            access = self._mint(user_id, scope, REFRESH_EXPIRES_IN)
            self.refresh[access] = (user_id, scope)
            return access, access

    def access_ok(self, token: str) -> bool:
        with self._lock:
            entry = self.access.get(token)
            return bool(entry and not entry.revoked and entry.expires_at > self.clock())

    def expire_access(self, token: str) -> None:
        """Test helper: make an access token look expired upstream."""
        with self._lock:
            if token in self.access:
                self.access[token].expires_at = 0

    def logout(self, token: str) -> bool:
        with self._lock:
            self.counters["logout"] += 1
            entry = self.access.get(token)
            if entry is None:
                return False
            entry.revoked = True
            for rt, (user_id, _) in list(self.refresh.items()):
                if user_id == entry.user_id:
                    del self.refresh[rt]
            return True

    def count(self, key: str) -> int:
        with self._lock:
            return self.counters[key]

    def bump(self, key: str) -> None:
        with self._lock:
            self.counters[key] += 1
