"""Copilot settings (contract M2 section 6).

Each value is read from Django settings first (so tests can override with the `settings`
fixture), then from the environment, then the default. Model IDs and keys are never hard-coded.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from django.conf import settings

DEFAULT_SEED_QUERIES = "thali,meals,biryani,dosa,wrap,paneer"
DEFAULT_JAIN_EXCLUDE = "onion,garlic,potato,aloo,carrot,beetroot,radish,ginger,mushroom"
DEFAULT_PROTEIN = "paneer,egg,chicken,fish,dal,rajma,chole,soya,tofu,sprouts,whey"
DEFAULT_EXCLUDE_CATEGORIES = "dessert,drink,beverage,add-on,addon,extras,dip,sauce,shake"
GEMINI_DEFAULT_BASE = "https://generativelanguage.googleapis.com"
GROQ_DEFAULT_BASE = "https://api.groq.com/openai/v1"


def _raw(name: str) -> object | None:
    if hasattr(settings, name):
        value: object = getattr(settings, name)
        return value
    return os.environ.get(name)


def get_str(name: str, default: str = "") -> str:
    value = _raw(name)
    return default if value is None else str(value).strip()


def get_int(name: str, default: int) -> int:
    value = _raw(name)
    if value is None or str(value).strip() == "":
        return default
    return int(str(value))


def get_float(name: str, default: float) -> float:
    value = _raw(name)
    if value is None or str(value).strip() == "":
        return default
    return float(str(value))


def get_bool(name: str, default: bool) -> bool:
    value = _raw(name)
    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def get_list(name: str, default: str) -> tuple[str, ...]:
    value = _raw(name)
    if isinstance(value, list | tuple):
        items = [str(v) for v in value]
    else:
        items = (default if value is None or str(value).strip() == "" else str(value)).split(",")
    return tuple(i.strip().lower() for i in items if i.strip())


def enabled() -> bool:
    return get_bool("COPILOT_ENABLED", True)


@dataclass(frozen=True)
class PlannerConfig:
    daily_turns: int
    headroom_bp: int
    seed_queries: tuple[str, ...]
    max_restaurants: int
    menu_pages: int
    retrieve_budget_seconds: float
    min_item_paise: int
    radius_m: int
    menu_cache_seconds: int
    jain_exclude: tuple[str, ...]
    protein_keywords: tuple[str, ...]
    exclude_categories: tuple[str, ...]


def planner() -> PlannerConfig:
    return PlannerConfig(
        daily_turns=get_int("COPILOT_DAILY_TURNS", 30),
        headroom_bp=get_int("COPILOT_HEADROOM_BP", 8500),
        seed_queries=get_list("COPILOT_SEED_QUERIES", DEFAULT_SEED_QUERIES),
        max_restaurants=get_int("COPILOT_MAX_RESTAURANTS", 6),
        menu_pages=get_int("COPILOT_MENU_PAGES", 2),
        retrieve_budget_seconds=get_float("COPILOT_RETRIEVE_BUDGET_SECONDS", 20.0),
        min_item_paise=get_int("COPILOT_MIN_ITEM_PAISE", 4000),
        radius_m=get_int("COPILOT_RADIUS_M", 3000),
        menu_cache_seconds=get_int("COPILOT_MENU_CACHE_SECONDS", 600),
        jain_exclude=get_list("COPILOT_JAIN_EXCLUDE", DEFAULT_JAIN_EXCLUDE),
        protein_keywords=get_list("COPILOT_PROTEIN_KEYWORDS", DEFAULT_PROTEIN),
        exclude_categories=get_list("COPILOT_EXCLUDE_CATEGORIES", DEFAULT_EXCLUDE_CATEGORIES),
    )


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    model: str
    base_url: str


@dataclass(frozen=True)
class LLMConfig:
    order: tuple[str, ...]
    timeout_seconds: float
    providers: dict[str, ProviderConfig]


def llm() -> LLMConfig:
    providers = {
        "gemini": ProviderConfig(
            "gemini",
            get_str("GEMINI_API_KEY"),
            get_str("GEMINI_MODEL"),
            get_str("GEMINI_BASE_URL", GEMINI_DEFAULT_BASE) or GEMINI_DEFAULT_BASE,
        ),
        "groq": ProviderConfig(
            "groq",
            get_str("GROQ_API_KEY"),
            get_str("GROQ_MODEL"),
            get_str("GROQ_BASE_URL", GROQ_DEFAULT_BASE) or GROQ_DEFAULT_BASE,
        ),
    }
    return LLMConfig(
        order=get_list("LLM_PROVIDER_ORDER", "gemini,groq"),
        timeout_seconds=get_float("LLM_TIMEOUT_SECONDS", 10.0),
        providers=providers,
    )
