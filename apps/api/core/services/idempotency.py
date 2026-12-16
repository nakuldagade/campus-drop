"""Idempotency-Key support for POSTs that create resources (contract section 1).

Usage in a handler (sync part, called through sync_to_async):

    outcome = idempotency.begin(user, key, "POST", path, body)
    if outcome.replay: return outcome.status, outcome.body
    ... do the work ...
    idempotency.complete(outcome.record, 201, response_body)
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import structlog
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.errors import IdempotencyInProgress, IdempotencyKeyReused, ValidationProblem
from core.models import IdempotencyRecord, IdempotencyStatus, User

KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
TTL = timedelta(hours=24)
logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Outcome:
    replay: bool
    record: IdempotencyRecord
    status: int | None = None
    body: Any = None


def validate_key(key: str) -> str:
    if not KEY_RE.match(key):
        raise ValidationProblem(
            errors=[
                {
                    "loc": ["header", "Idempotency-Key"],
                    "msg": "Must be 1-128 characters of A-Z a-z 0-9 _ -",
                    "type": "value_error",
                }
            ]
        )
    return key


def request_hash(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _stale_after() -> timedelta:
    return timedelta(seconds=settings.IDEMPOTENCY_IN_PROGRESS_TTL_SECONDS)


def begin(user: User, key: str, method: str, path: str, body: Any) -> Outcome:
    """Claim the key, or replay the stored response.

    A fresh IN_PROGRESS row raises IdempotencyInProgress (409). One older than
    IDEMPOTENCY_IN_PROGRESS_TTL_SECONDS is a crashed attempt and is reclaimed (replay=False).
    The reclaimer must still verify side effects with the upstream before repeating them
    (CLAUDE.md rule 3: check get_food_orders before re-placing an order).
    """
    validate_key(key)
    digest = request_hash(body)
    now = timezone.now()
    with transaction.atomic():
        IdempotencyRecord.objects.filter(user=user, key=key, expires_at__lte=now).delete()
        try:
            with transaction.atomic():
                record = IdempotencyRecord.objects.create(
                    user=user,
                    key=key,
                    method=method[:8],
                    path=path[:255],
                    request_hash=digest,
                    expires_at=now + TTL,
                )
            return Outcome(replay=False, record=record)
        except IntegrityError:
            pass
        # Everything below is decided while holding the row lock.
        record = IdempotencyRecord.objects.select_for_update().get(user=user, key=key)
        if (
            record.request_hash != digest
            or record.method != method[:8]
            or record.path != path[:255]
        ):
            raise IdempotencyKeyReused()
        if record.status == IdempotencyStatus.COMPLETED:
            return Outcome(
                replay=True, record=record, status=record.response_status, body=record.response_body
            )
        if record.created_at > now - _stale_after():
            raise IdempotencyInProgress()
        record.created_at = now
        record.expires_at = now + TTL
        record.save(update_fields=["created_at", "expires_at"])
        logger.warning("idempotency_reclaimed_stale")
        return Outcome(replay=False, record=record)


def complete(record: IdempotencyRecord, status: int, body: Any) -> None:
    IdempotencyRecord.objects.filter(pk=record.pk).update(
        status=IdempotencyStatus.COMPLETED, response_status=status, response_body=body
    )


def abandon(record: IdempotencyRecord) -> None:
    """Release the key after a failed first attempt so the client can retry."""
    IdempotencyRecord.objects.filter(pk=record.pk, status=IdempotencyStatus.IN_PROGRESS).delete()
