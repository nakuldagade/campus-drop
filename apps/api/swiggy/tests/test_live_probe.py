"""The live probe prints response SHAPES only: never values, and it never calls a write tool."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.models import User
from swiggy.management.commands import swiggy_live_probe as probe
from swiggy.tests.conftest import Fake

pytestmark = pytest.mark.django_db


def test_shape_keeps_names_and_types_but_never_values() -> None:
    payload = {
        "restaurantName": "Secret Biryani House",
        "total": 349,
        "address": {"addressLine": "12 Hidden Lane", "lat": 19.1, "phone": None},
        "orders": [{"orderId": "ord-9921", "ok": True}, {"orderId": "ord-9922", "extra": [1]}],
    }
    text = "\n".join(probe.render(probe.shape(payload)))
    for leaked in ("Secret Biryani", "349", "Hidden Lane", "19.1", "ord-9921", "ord-9922"):
        assert leaked not in text
    for kept in ("restaurantName: str", "total: int", "addressLine: str", "lat: float",
                 "phone: null", "orderId: str", "ok: bool", "extra:"):  # fmt: skip
        assert kept in text
    assert "2 x" in text  # list length is shown, merged across items


def test_status_words_are_the_only_values_printed() -> None:
    outline = probe.shape({"orderStatus": "DELIVERED", "orderId": "ord-1", "status": 3})
    text = "\n".join(probe.render(outline))
    assert "orderStatus: str = 'DELIVERED'" in text
    assert "ord-1" not in text
    assert "status: int" in text  # a non-string status is a type only


def test_empty_and_scalar_lists() -> None:
    assert probe.shape({"a": []}) == {"a": "[] (empty)"}
    assert probe.shape({"a": ["x", "y"]}) == {"a": ["2 x str"]}


def test_the_allowlist_has_reads_only() -> None:
    for tool in probe.READ_ONLY:
        assert not tool.startswith(("place_", "book_", "create_", "update_", "flush_", "apply_"))
        assert tool not in {"confirm_order", "cancel_order"}


def test_unknown_user_is_rejected() -> None:
    with pytest.raises(CommandError, match="No such user"):
        call_command("swiggy_live_probe", email="nobody@example.edu", stdout=StringIO())


def test_runs_against_the_fake_and_warns_it_is_not_live(fake: Fake, connected_user: User) -> None:
    out = StringIO()
    call_command("swiggy_live_probe", email=connected_user.email, stdout=out)
    text = out.getvalue()
    assert "Not live" in text
    for section in ("get_addresses", "search_restaurants", "get_food_orders", "track_food_order"):
        assert f"== {section} ==" in text
    # nothing is ordered by a probe
    assert fake.count("place_food_order") == 0
    assert fake.count("update_food_cart") == 0
