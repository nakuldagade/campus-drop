"""Per-request dependencies. Tests and evals replace these (fake MCP source, recorded LLM)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from copilot.llm.router import LLMRouter, build_router
from copilot.services.sources import FoodSource, McpFoodSource
from core.hashing import hash_user_id

if TYPE_CHECKING:
    from core.models import User


def source_for(user: User) -> FoodSource:
    return McpFoodSource(user.pk)


def router_for(user: User) -> LLMRouter:
    return build_router(hash_user_id(user.pk))
