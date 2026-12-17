"""Bridge from core to the drop app (export, pre-deletion cancel, retention).

core never imports drop at module load; the hooks are imported lazily inside each function.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from datetime import datetime

    from core.models import User

logger = structlog.get_logger(__name__)


def _hooks() -> Any:
    return importlib.import_module("drop.services.account_hooks")


def export_for_user(user: User) -> dict[str, Any]:
    result: dict[str, Any] = _hooks().export_user(user)
    return result


async def cancel_hosted_rooms(user: User) -> None:
    """Best effort: a failure is logged and never blocks account deletion."""
    try:
        await _hooks().cancel_hosted_rooms(user)
    except Exception as exc:
        logger.warning("drop_cancel_failed", error_class=type(exc).__name__)


def purge(now: datetime | None = None) -> dict[str, int]:
    result: dict[str, int] = _hooks().purge(now)
    return result
