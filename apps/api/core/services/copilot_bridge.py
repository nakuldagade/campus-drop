"""Bridge from core to the Copilot app (export, retention, readiness), imported lazily.

Readiness (`/readyz`) makes no LLM call, so there is no cost or rate limit: it reports the
configuration and the last outcome this process saw per provider (`core.services.provider_health`).
Statuses, none of which fail `/readyz` because Copilot falls back to templates:
- disabled      COPILOT_ENABLED is off.
- unconfigured  enabled, but no provider has both a key and a model, so only templates run.
- unknown       configured, no call seen yet in this process.
- ok            no configured provider's last call failed, and at least one has answered.
- degraded      at least one configured provider's last call failed (see its reason code).
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from core.services import provider_health

if TYPE_CHECKING:
    from datetime import datetime

    from core.models import User


def _hooks() -> Any:
    return importlib.import_module("copilot.services.retention")


def export_for_user(user: User) -> dict[str, Any]:
    result: dict[str, Any] = _hooks().export_for(user)
    return result


def purge(now: datetime | None = None) -> dict[str, int]:
    result: dict[str, int] = _hooks().purge_expired(now)
    return result


def readiness() -> dict[str, Any]:
    conf = importlib.import_module("copilot.conf")
    if not conf.enabled():
        return {"status": "disabled", "providers": []}
    cfg = conf.llm()
    providers: list[dict[str, Any]] = []
    for name in cfg.order:
        pc = cfg.providers.get(name)
        if pc is None or not pc.api_key or not pc.model:
            continue
        outcome = provider_health.last(name)
        providers.append(
            {
                "name": name,
                "status": outcome.status if outcome else "unknown",
                "reason": outcome.reason if outcome else None,
                "at": outcome.at if outcome else None,
            }
        )
    if not providers:
        return {"status": "unconfigured", "providers": []}
    statuses = {p["status"] for p in providers}
    if "error" in statuses:
        status = "degraded"
    elif statuses == {"unknown"}:
        status = "unknown"
    else:
        status = "ok"
    return {"status": status, "providers": providers}
