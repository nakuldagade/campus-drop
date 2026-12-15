"""Shared fixtures: an in-memory FakeState and the app served by uvicorn on a free port."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
import uvicorn
from starlette.testclient import TestClient

from fake_mcp.app import create_app
from fake_mcp.state import FakeState, s256

REDIRECT = "http://localhost:8000/api/v1/auth/swiggy/callback"
VERIFIER = "v" * 64


@dataclass
class LiveServer:
    base: str
    state: FakeState


@pytest.fixture
def state() -> FakeState:
    return FakeState()


@pytest.fixture
def client(state: FakeState) -> Iterator[TestClient]:
    with TestClient(create_app(state), follow_redirects=False) as c:
        yield c


@pytest.fixture(scope="module")
def live() -> Iterator[LiveServer]:
    fake = FakeState()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(
        uvicorn.Config(create_app(fake), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:  # pragma: no cover
            raise RuntimeError("fake server did not start")
        time.sleep(0.02)
    yield LiveServer(f"http://127.0.0.1:{port}", fake)
    server.should_exit = True
    thread.join(timeout=5)


def issue_token(state: FakeState) -> str:
    """Register a client and run the code grant directly against the state."""
    registered = state.register([REDIRECT], "test")
    code = state.issue_code(registered.client_id, REDIRECT, s256(VERIFIER), "mcp:tools")
    result = state.exchange_code(code, VERIFIER, REDIRECT)
    assert result is not None
    return result[0]
