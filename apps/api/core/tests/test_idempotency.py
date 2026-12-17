from datetime import timedelta

import pytest
from freezegun import freeze_time

from core.errors import IdempotencyInProgress, IdempotencyKeyReused, ValidationProblem
from core.models import IdempotencyRecord, User
from core.services import idempotency

pytestmark = pytest.mark.django_db
BODY = {"name": "room", "items": [1, 2]}


def test_first_call_is_new_then_replay_returns_stored_response(user: User) -> None:
    first = idempotency.begin(user, "key-1", "POST", "/rooms", BODY)
    assert not first.replay
    idempotency.complete(first.record, 201, {"id": "abc"})
    again = idempotency.begin(user, "key-1", "POST", "/rooms", {"items": [1, 2], "name": "room"})
    assert again.replay and (again.status, again.body) == (201, {"id": "abc"})


def test_different_body_is_reuse_error(user: User) -> None:
    first = idempotency.begin(user, "key-1", "POST", "/rooms", BODY)
    idempotency.complete(first.record, 201, {})
    with pytest.raises(IdempotencyKeyReused):
        idempotency.begin(user, "key-1", "POST", "/rooms", {**BODY, "name": "other"})


def test_in_progress_conflict_and_abandon(user: User) -> None:
    first = idempotency.begin(user, "key-1", "POST", "/rooms", BODY)
    with pytest.raises(IdempotencyInProgress):
        idempotency.begin(user, "key-1", "POST", "/rooms", BODY)
    idempotency.abandon(first.record)
    assert not idempotency.begin(user, "key-1", "POST", "/rooms", BODY).replay


def test_keys_are_scoped_per_user(user: User) -> None:
    other = User.objects.create_user("o@svkmmumbai.onmicrosoft.com")
    idempotency.begin(user, "same", "POST", "/rooms", BODY)
    assert not idempotency.begin(other, "same", "POST", "/rooms", BODY).replay


def test_records_expire_after_24h(user: User) -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        first = idempotency.begin(user, "key-1", "POST", "/rooms", BODY)
        idempotency.complete(first.record, 201, {"n": 1})
        clock.tick(timedelta(hours=24, seconds=1))
        fresh = idempotency.begin(user, "key-1", "POST", "/rooms", {"different": True})
        assert not fresh.replay
    assert IdempotencyRecord.objects.count() == 1


@pytest.mark.parametrize("key", ["", "has space", "x" * 129, "bad/slash", "emoji\u2603"])
def test_key_format_validated(user: User, key: str) -> None:
    with pytest.raises(ValidationProblem):
        idempotency.begin(user, key, "POST", "/rooms", BODY)


def test_stale_in_progress_is_reclaimable_but_fresh_is_409(user: User) -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        crashed = idempotency.begin(user, "key-1", "POST", "/orders", BODY)
        clock.tick(timedelta(seconds=60))
        with pytest.raises(IdempotencyInProgress):
            idempotency.begin(user, "key-1", "POST", "/orders", BODY)
        clock.tick(timedelta(seconds=61))  # past the 120 s reclaim TTL
        reclaimed = idempotency.begin(user, "key-1", "POST", "/orders", BODY)
        assert not reclaimed.replay and reclaimed.record.pk == crashed.record.pk
        # The reclaim restarted the clock: a concurrent third caller is blocked again.
        with pytest.raises(IdempotencyInProgress):
            idempotency.begin(user, "key-1", "POST", "/orders", BODY)
    assert IdempotencyRecord.objects.count() == 1


def test_stale_in_progress_with_different_body_is_still_reuse_error(user: User) -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        idempotency.begin(user, "key-1", "POST", "/orders", BODY)
        clock.tick(timedelta(minutes=10))
        with pytest.raises(IdempotencyKeyReused):
            idempotency.begin(user, "key-1", "POST", "/orders", {"other": 1})


def test_completed_is_replayed_even_when_old(user: User) -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        first = idempotency.begin(user, "key-1", "POST", "/orders", BODY)
        idempotency.complete(first.record, 201, {"id": 1})
        clock.tick(timedelta(hours=1))
        assert idempotency.begin(user, "key-1", "POST", "/orders", BODY).replay
