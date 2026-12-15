"""Soft coupling to the swiggy app so core never imports it at module load.

The swiggy models and `revoke_for_user` hook may not exist yet (parallel work); every helper
degrades to a safe default.
"""

from __future__ import annotations

import importlib
import inspect
from typing import TYPE_CHECKING, Any

import structlog
from asgiref.sync import sync_to_async
from django.apps import apps
from django.core.exceptions import AppRegistryNotReady

if TYPE_CHECKING:
    from core.models import User

_CONNECTION_LABEL = "swiggy.SwiggyConnection"
logger = structlog.get_logger(__name__)


def _connection_model() -> Any | None:
    try:
        return apps.get_model(_CONNECTION_LABEL)
    except (LookupError, AppRegistryNotReady):
        return None


def get_connection(user: User) -> Any | None:
    model = _connection_model()
    if model is None:
        return None
    return model.objects.filter(user=user).first()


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

    TODO(swiggy): remove the ImportError guard once swiggy.services lands. Failures never block
    account deletion.
    """
    try:
        services = importlib.import_module("swiggy.services")
        hook = services.revoke_for_user
    except (ImportError, AttributeError):
        logger.info("swiggy_revoke_hook_missing")
        return
    try:
        if inspect.iscoroutinefunction(hook):
            await hook(user)
        else:
            await sync_to_async(hook)(user)
    except Exception as exc:
        logger.warning("swiggy_revoke_failed", error_class=type(exc).__name__)
