"""ADR 0011 token tests: signature, expiry, scope, binding, single use, supersession."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from hypothesis import given, settings
from hypothesis import strategies as st

from core.models import ConfirmationToken
from core.services import confirmation as conf
from core.services.confirmation import ConfirmationInvalid, food_binding
from drop.tests import factories as f

P = "food_place"


def binding(**over: object) -> dict[str, object]:
    base = {
        "room_version": 3,
        "items_hash": "h" * 64,
        "to_pay_paise": 45000,
        "payment_method": "COD",
        "coupon_code": "",
        "restaurant_id": "r1",
        "address_id": "a1",
    }
    base.update(over)
    return food_binding(**base)


@pytest.fixture
def ctx(db: None):
    campus, _ = f.make_campus()
    user = f.make_user(f.make_section(campus))
    return user, uuid.uuid4()


def reason_of(fn) -> str:
    with pytest.raises(ConfirmationInvalid) as err:
        fn()
    return err.value.reason


def test_issue_and_consume_once(ctx) -> None:
    user, sub = ctx
    token, exp = conf.issue(P, sub, user, binding())
    assert token.startswith("cdt1.")
    assert exp - timezone.now() <= timedelta(seconds=300)
    conf.verify_and_consume(token, P, sub, user, binding())
    assert reason_of(lambda: conf.verify_and_consume(token, P, sub, user, binding())) == "used"


def test_tamper_and_garbage(ctx) -> None:
    user, sub = ctx
    token, _ = conf.issue(P, sub, user, binding())
    head, payload, sig = token.split(".")
    assert (
        reason_of(
            lambda: conf.verify_and_consume(
                f"{head}.{payload}.{sig[:-2]}AA", P, sub, user, binding()
            )
        )
        == "invalid"
    )
    assert (
        reason_of(lambda: conf.verify_and_consume("nonsense", P, sub, user, binding())) == "invalid"
    )
    assert (
        reason_of(
            lambda: conf.verify_and_consume(f"{head}.{payload}x.{sig}", P, sub, user, binding())
        )
        == "invalid"
    )


def test_expiry(ctx) -> None:
    user, sub = ctx
    token, exp = conf.issue(P, sub, user, binding())
    late = exp + timedelta(seconds=1)
    assert (
        reason_of(lambda: conf.verify_and_consume(token, P, sub, user, binding(), now=late))
        == "expired"
    )
    just = exp - timedelta(seconds=1)
    conf.verify_and_consume(token, P, sub, user, binding(), now=just)


def test_cross_subject_user_purpose(ctx) -> None:
    user, sub = ctx
    other = f.make_user(None)
    token, _ = conf.issue(P, sub, user, binding())
    assert (
        reason_of(lambda: conf.verify_and_consume(token, P, uuid.uuid4(), user, binding()))
        == "invalid"
    )
    assert reason_of(lambda: conf.verify_and_consume(token, P, sub, other, binding())) == "invalid"
    assert (
        reason_of(lambda: conf.verify_and_consume(token, "dineout_book", sub, user, binding()))
        == "invalid"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("room_version", 4),
        ("items_hash", "x" * 64),
        ("to_pay_paise", 45001),
        ("payment_method", "UPI"),
        ("coupon_code", "SAVE"),
        ("restaurant_id", "r2"),
        ("address_id", "a2"),
    ],
)
def test_binding_mismatch_each_field(ctx, field: str, value: object) -> None:
    user, sub = ctx
    token, _ = conf.issue(P, sub, user, binding())
    assert (
        reason_of(lambda: conf.verify_and_consume(token, P, sub, user, binding(**{field: value})))
        == "mismatch"
    )
    # A failed attempt does not burn the token.
    conf.verify_and_consume(token, P, sub, user, binding())


def test_supersession(ctx) -> None:
    user, sub = ctx
    first, _ = conf.issue(P, sub, user, binding())
    second, _ = conf.issue(P, sub, user, binding(payment_method="UPI"))
    assert (
        reason_of(lambda: conf.verify_and_consume(first, P, sub, user, binding())) == "superseded"
    )
    conf.verify_and_consume(second, P, sub, user, binding(payment_method="UPI"))
    assert (
        ConfirmationToken.objects.filter(subject_id=sub, superseded_at__isnull=False).count() == 1
    )


def test_token_not_stored(ctx) -> None:
    user, sub = ctx
    token, _ = conf.issue(P, sub, user, binding())
    row = ConfirmationToken.objects.get(subject_id=sub)
    assert token not in {row.binding_hash, str(row.pk)}


@settings(max_examples=60, deadline=None)
@given(
    field=st.sampled_from(
        [
            "room_version",
            "items_hash",
            "to_pay_paise",
            "payment_method",
            "coupon_code",
            "restaurant_id",
            "address_id",
        ]
    ),
    n=st.integers(1, 10**6),
)
def test_any_single_field_change_changes_hash(field: str, n: int) -> None:
    base = binding()
    changed = dict(base)
    changed[field] = f"{base[field]}-{n}"
    assert conf.binding_hash(base) != conf.binding_hash(changed)
