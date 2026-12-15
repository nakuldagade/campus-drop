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

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.errors import IdempotencyInProgress, IdempotencyKeyReused, ValidationProblem
from core.models import IdempotencyRecord, IdempotencyStatus, User

KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
TTL = timedelta(hours=24)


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


def begin(user: User, key: str, method: str, path: str, body: Any) -> Outcome:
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
        record = IdempotencyRecord.objects.select_for_update().get(user=user, key=key)
    if record.request_hash != digest or record.method != method[:8] or record.path != path[:255]:
        raise IdempotencyKeyReused()
    if record.status != IdempotencyStatus.COMPLETED:
        raise IdempotencyInProgress()
    return Outcome(
        replay=True, record=record, status=record.response_status, body=record.response_body
    )


def complete(record: IdempotencyRecord, status: int, body: Any) -> None:
    IdempotencyRecord.objects.filter(pk=record.pk).update(
        status=IdempotencyStatus.COMPLETED, response_status=status, response_body=body
    )


def abandon(record: IdempotencyRecord) -> None:
    """Release the key after a failed first attempt so the client can retry."""
    IdempotencyRecord.objects.filter(pk=record.pk, status=IdempotencyStatus.IN_PROGRESS).delete()
