import asyncio
from typing import Any

import pytest
from django.test import Client

from core.services import health, provider_health

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _no_llm_env(settings) -> None:
    """Readiness tests never depend on a developer's real LLM keys from .env."""
    settings.GEMINI_API_KEY = settings.GROQ_API_KEY = ""
    settings.GEMINI_MODEL = settings.GROQ_MODEL = ""
    settings.COPILOT_ENABLED = True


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
        "copilot": {"status": "unconfigured", "providers": []},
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


# ---- Copilot section of /readyz ---------------------------------------------------------------


def _copilot(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    async def ok() -> bool:
        return True

    monkeypatch.setattr(health, "check_mcp_base", ok)
    res = Client().get("/api/v1/readyz")
    assert res.status_code == 200  # Copilot trouble never fails readiness
    assert res.json()["status"] == "ready"
    body: dict[str, Any] = res.json()["copilot"]
    return body


def _configure(settings, *names: str) -> None:
    settings.COPILOT_ENABLED = True
    settings.LLM_PROVIDER_ORDER = "gemini,groq"
    for name in names:
        setattr(settings, f"{name.upper()}_API_KEY", "key-not-shown")
        setattr(settings, f"{name.upper()}_MODEL", "some-model")


def test_readyz_copilot_disabled(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.COPILOT_ENABLED = False
    assert _copilot(monkeypatch) == {"status": "disabled", "providers": []}


def test_readyz_copilot_unconfigured_without_key_and_model(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(settings)
    settings.GEMINI_API_KEY = "key-but-no-model"
    settings.GEMINI_MODEL = ""
    assert _copilot(monkeypatch) == {"status": "unconfigured", "providers": []}


def test_readyz_copilot_unknown_until_a_call_is_seen(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(settings, "gemini", "groq")
    body = _copilot(monkeypatch)
    assert body["status"] == "unknown"
    assert [(p["name"], p["status"], p["reason"]) for p in body["providers"]] == [
        ("gemini", "unknown", None),
        ("groq", "unknown", None),
    ]


def test_readyz_copilot_reports_a_retired_model_as_degraded(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The silent-fallback case: a retired model answers 404, Copilot used templates."""
    _configure(settings, "gemini", "groq")
    provider_health.record("gemini", ok=False, reason="http_404")
    provider_health.record("groq", ok=True)
    body = _copilot(monkeypatch)
    assert body["status"] == "degraded"
    gem, grq = body["providers"]
    assert (gem["name"], gem["status"], gem["reason"]) == ("gemini", "error", "http_404")
    assert gem["at"] is not None
    assert (grq["name"], grq["status"], grq["reason"]) == ("groq", "ok", None)


def test_readyz_copilot_recovers_after_a_good_call(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(settings, "gemini")
    provider_health.record("gemini", ok=False, reason="http_404")
    assert _copilot(monkeypatch)["status"] == "degraded"
    provider_health.record("gemini", ok=True)
    assert _copilot(monkeypatch)["status"] == "ok"


def test_readyz_copilot_never_leaks_keys_or_models(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(settings, "gemini")
    provider_health.record("gemini", ok=False, reason="http_404")
    res = Client().get("/api/v1/readyz")
    text = res.content.decode()
    assert "key-not-shown" not in text and "some-model" not in text
