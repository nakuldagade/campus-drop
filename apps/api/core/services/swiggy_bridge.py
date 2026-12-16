"""Bridge from core to the swiggy app (connection export and the DELETE /me revoke hook).

core never imports swiggy at module load (swiggy imports core); the revoke hook is imported
lazily inside the function.
"""

from __future__ import annotations

import importlib
import inspect
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.apps import apps

if TYPE_CHECKING:
    from core.models import User

_CONNECTION_LABEL = "swiggy.SwiggyConnection"
logger = structlog.get_logger(__name__)


def _connection_model() -> Any:
    return apps.get_model(_CONNECTION_LABEL)


def get_connection(user: User) -> Any | None:
    return _connection_model().objects.filter(user=user).first()


def is_connected(user: User) -> bool:
    conn = get_connection(user)
    return bool(conn is not None and conn.status == "active")


def connection_summary(user: User) -> dict[str, Any] | None:
    """Export view of the connection. Never includes tokens."""
    conn = get_connection(user)
    if conn is None:
        return None

    return {
        "connected": conn.status == "active",
        "connected_at": conn.connected_at,
        "expires_at": conn.expires_at,
        "scope": conn.scope or None,
        "revoked_at": conn.revoked_at,
    }


async def revoke_for_user(user: User) -> None:
    """Best-effort upstream logout and token wipe via swiggy.services.revoke_for_user.

    Any failure (including an import problem) is logged as a warning and never blocks account
    deletion.
    """
    try:
        hook = importlib.import_module("swiggy.services").revoke_for_user
        if inspect.iscoroutinefunction(hook):
            await hook(user)
        else:
            await sync_to_async(hook)(user)
    except Exception as exc:
        logger.warning("swiggy_revoke_failed", error_class=type(exc).__name__)
