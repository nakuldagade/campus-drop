"""Bridge from core to the Copilot app (export and retention), imported lazily like drop_bridge."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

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
