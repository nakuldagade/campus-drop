"""CI gate for the Copilot evals: fake MCP server (real transport) + recorded LLM responses.

within_budget and prices_sourced must be 100%, every case expectation must hold, diet-label
precision must be >= 0.9. `COPILOT_EVAL_LIVE_LLM=1` (manual only) uses real providers from env.
"""

from __future__ import annotations

import os

import pytest
from django.core.cache import cache

from copilot.evals import run_evals
from copilot.services.sources import McpFoodSource
from core.models import AuditEvent, User
from swiggy.tests.conftest import drive

pytestmark = pytest.mark.django_db
LIVE = os.environ.get("COPILOT_EVAL_LIVE_LLM") == "1"
READ_TOOLS = {"get_addresses", "search_restaurants", "search_menu", "get_restaurant_menu"}


@pytest.fixture
def local_cache(settings) -> None:
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.COPILOT_ENABLED = True
    if not LIVE:
        for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "GEMINI_MODEL", "GROQ_MODEL"):
            setattr(settings, name, "")
    cache.clear()


@pytest.mark.usefixtures("fake", "local_cache")
def test_eval_set_meets_gates(connected_user: User) -> None:
    report = drive(run_evals.run_all(McpFoodSource(connected_user.pk), live=LIVE))
    print("\n" + report.render())
    assert len(report.results) == 20
    assert report.within_budget == 1.0, report.render()
    assert report.prices_sourced == 1.0, report.render()
    assert report.diet_precision >= 0.9, report.render()
    if not LIVE:
        assert report.expectations == 1.0, report.render()
    # The Copilot reads menus only: every audited Swiggy call is a read tool.
    tools = set(
        AuditEvent.objects.filter(event="mcp.call").values_list("tool", flat=True).distinct()
    )
    assert tools, "no Swiggy calls were audited"
    assert tools <= READ_TOOLS, tools
