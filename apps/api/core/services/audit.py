"""Payload-free audit events (DPDP): correlation id, tool, hashed user, duration, status."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import structlog
from asgiref.sync import sync_to_async

from core.hashing import hash_user_id
from core.models import AuditEvent, AuditStatus

if TYPE_CHECKING:
    from core.models import User

_NAMESPACE = uuid.UUID("6f1c2f58-6b7e-4a58-9d0e-0a5f4c6e7b11")


def correlation_uuid(raw: str | None = None) -> uuid.UUID:
    """Current correlation id as a UUID (request ids that are not UUIDs map deterministically)."""
    value = raw or str(structlog.contextvars.get_contextvars().get("correlation_id", ""))
    if not value:
        return uuid.uuid4()
    try:
        return uuid.UUID(value)
    except ValueError:
        return uuid.uuid5(_NAMESPACE, value)


def record(
    event: str,
    *,
    status: str = AuditStatus.OK,
    user: User | None = None,
    hashed_user: str = "",
    server: str = "",
    tool: str = "",
    error_class: str = "",
    duration_ms: int = 0,
    correlation_id: str | None = None,
) -> AuditEvent:
    return AuditEvent.objects.create(
        correlation_id=correlation_uuid(correlation_id),
        event=event,
        server=server,
        tool=tool,
        hashed_user=hashed_user or (hash_user_id(user.id) if user else ""),
        status=status,
        error_class=error_class[:64],
        duration_ms=max(duration_ms, 0),
    )


arecord = sync_to_async(record)
