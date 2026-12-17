"""Copilot fixtures. Unit tests use a local-memory cache so they never touch the database."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pytest_django.fixtures import Settings as SettingsWrapper

from copilot.services import drop_gateway

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@pytest.fixture
def locmem(settings: SettingsWrapper) -> Iterator[None]:
    settings.CACHES = LOCMEM
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _no_llm_env(settings: SettingsWrapper) -> None:
    """Tests never call a real LLM: providers are disabled unless a test configures them."""
    settings.GEMINI_API_KEY = ""
    settings.GROQ_API_KEY = ""
    settings.GEMINI_MODEL = ""
    settings.GROQ_MODEL = ""
    settings.COPILOT_ENABLED = True


@pytest.fixture(autouse=True)
def _reset_gateway() -> Iterator[None]:
    yield
    drop_gateway.set_gateway(None)
