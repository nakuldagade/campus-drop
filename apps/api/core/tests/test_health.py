import asyncio

import pytest
from django.test import Client

from core.services import health

pytestmark = pytest.mark.django_db


def test_healthz_is_static_ok() -> None:
    assert Client().get("/api/v1/healthz").json() == {"status": "ok"}


def test_readyz_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    async def ok() -> bool:
        return True

    monkeypatch.setattr(health, "check_mcp_base", ok)
    res = Client().get("/api/v1/readyz")
    assert res.status_code == 200
    assert res.json() == {
        "status": "ready",
        "mcp_mode": "fake",
        "checks": {"database": "ok", "mcp_base": "ok"},
    }


def test_readyz_not_ready_leaks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def down() -> bool:
        return False

    monkeypatch.setattr(health, "check_mcp_base", down)
    res = Client().get("/api/v1/readyz")
    assert res.status_code == 503
    assert res.json()["checks"] == {"database": "ok", "mcp_base": "fail"}
    assert res.json()["status"] == "not_ready"
    assert "localhost" not in res.content.decode()


def test_mcp_base_check_connects_to_a_listening_port(settings) -> None:
    async def scenario() -> tuple[bool, bool]:
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        settings.SWIGGY_MCP_BASE = f"http://127.0.0.1:{port}"
        up = await health.check_mcp_base()
        server.close()
        await server.wait_closed()
        settings.SWIGGY_MCP_BASE = f"http://127.0.0.1:{port}"
        down = await health.check_mcp_base()
        return up, down

    up, down = asyncio.run(scenario())
    assert up is True and down is False


def test_mcp_base_check_without_host_fails(settings) -> None:
    settings.SWIGGY_MCP_BASE = "not a url"
    assert asyncio.run(health.check_mcp_base()) is False


def test_readyz_is_rate_limited_per_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    from freezegun import freeze_time

    async def ok() -> bool:
        return True

    monkeypatch.setattr(health, "check_mcp_base", ok)
    monkeypatch.setattr(health, "check_database", ok)
    client = Client(REMOTE_ADDR="198.51.100.77")
    with freeze_time("2026-12-15 10:00:00"):  # one fixed rate-limit window
        codes = [client.get("/api/v1/readyz").status_code for _ in range(31)]
        other = Client(REMOTE_ADDR="198.51.100.78").get("/api/v1/readyz").status_code
    assert codes[:30] == [200] * 30 and codes[30] == 429
    assert other == 200
