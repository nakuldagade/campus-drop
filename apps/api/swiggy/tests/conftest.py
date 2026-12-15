"""Swiggy test fixtures: the real fake MCP server (apps/fake-mcp) on a free localhost port.

MCP_MODE is forced to fake by config.settings.test; the base URL points at 127.0.0.1. Tests that
touch the DB from worker threads (run_sync, async views) use transactional DB access.
"""

from __future__ import annotations

import importlib
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import uvicorn
from asgiref.sync import async_to_sync, sync_to_async
from cryptography.fernet import Fernet
from django.conf import settings
from pytest_django.fixtures import Settings as SettingsWrapper

from core.models import User
from swiggy import oauth, registry, vault

FAKE_MCP_DIR = Path(__file__).resolve().parents[3] / "fake-mcp"
TEST_KEY = Fernet.generate_key().decode()


@dataclass
class Fake:
    base: str
    state: Any  # fake_mcp.state.FakeState (separate uv project, imported dynamically)

    def count(self, key: str) -> int:
        return int(self.state.count(key))


@pytest.fixture(scope="session")
def fake_server() -> Iterator[Fake]:
    if str(FAKE_MCP_DIR) not in sys.path:
        sys.path.insert(0, str(FAKE_MCP_DIR))
    app_module = importlib.import_module("fake_mcp.app")
    state_module = importlib.import_module("fake_mcp.state")
    state = state_module.FakeState()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(
        uvicorn.Config(app_module.create_app(state), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:  # pragma: no cover
            raise RuntimeError("fake MCP server did not start")
        time.sleep(0.02)
    yield Fake(base=f"http://127.0.0.1:{port}", state=state)
    server.should_exit = True
    thread.join(timeout=5)


def drive[T](awaitable: Awaitable[T]) -> T:
    """Run a coroutine from a sync test. Django's test DB connection lives on the main thread and is
    invisible to a pytest-asyncio loop, so DB-backed tests stay sync and drive coroutines here;
    run_sync's thread_sensitive hop then lands back on the main thread's connection."""

    async def _await() -> T:
        return await awaitable

    return async_to_sync(_await)()


async def _run_sync_on_test_connection(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Test stand-in for oauth.run_sync: blocking work on the thread holding the test transaction."""
    return await sync_to_async(fn, thread_sensitive=True)(*args, **kwargs)


@pytest.fixture(autouse=True)
def _run_sync_mode(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rollback-based `db` tests cannot see rows written from worker threads. Only tests marked
    django_db(transaction=True) exercise the real worker-thread run_sync (and real row locks)."""
    marker = request.node.get_closest_marker("django_db")
    transactional = bool(marker and marker.kwargs.get("transaction"))
    if not transactional and "transactional_db" not in request.fixturenames:
        monkeypatch.setattr(oauth, "run_sync", _run_sync_on_test_connection)


@pytest.fixture(autouse=True)
def swiggy_settings(settings: SettingsWrapper) -> Iterator[SettingsWrapper]:
    settings.FERNET_KEYS = [TEST_KEY]
    settings.MCP_MODE = "fake"
    settings.FRONTEND_ORIGIN = "http://localhost:5173"
    settings.SWIGGY_OAUTH_REDIRECT_URI = "http://localhost:8000/api/v1/auth/swiggy/callback"
    oauth.clear_discovery_cache()
    registry.default_registry.clear()
    yield settings
    oauth.clear_discovery_cache()
    registry.default_registry.clear()
    vault._build.cache_clear()


@pytest.fixture
def fake(fake_server: Fake, swiggy_settings: SettingsWrapper) -> Fake:
    fake_server.state.reset()
    swiggy_settings.SWIGGY_MCP_BASE = fake_server.base
    return fake_server


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record backoff sleeps instead of sleeping (retry timing tests never really sleep)."""
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("swiggy.retry.async_sleep", fake_sleep)
    return slept


def authorize(url: str) -> dict[str, str]:
    """Follow the fake authorize URL (auto-approve) and return the callback query."""
    response = httpx.get(url, follow_redirects=False, timeout=10)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(settings.SWIGGY_OAUTH_REDIRECT_URI + "?")
    return {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}


def connect(user: User, return_to: str | None = None) -> dict[str, str]:
    """Run the full OAuth flow against the fake server (sync). Returns the callback query."""
    url, _ = oauth.start_authorization(user, return_to)
    query = authorize(url)
    oauth.complete_authorization(user, code=query["code"], state=query["state"], error=None)
    return query


@pytest.fixture
def make_user(db: None) -> Callable[[str], User]:
    def _make(local: str = "student") -> User:
        return User.objects.create_user(f"{local}@svkmmumbai.onmicrosoft.com")

    return _make


@pytest.fixture
def connected_user(fake: Fake, make_user: Callable[[str], User]) -> User:
    user = make_user("connected")
    connect(user)
    return user
