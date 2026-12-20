"""DEV ONLY call log behind the web call panel: recording, scoping, and the endpoint."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from django.test import Client
from pytest_django.fixtures import Settings as SettingsWrapper

from core.models import User
from core.testing import ApiClient
from swiggy import calllog
from swiggy.client import SwiggyMcp
from swiggy.errors import SwiggyClientError
from swiggy.hashing import hash_user_id
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, connect, drive

pytestmark = pytest.mark.django_db

CART_ARGS = {"addressId": "addr-fixture-campus-gate1"}


@pytest.fixture(autouse=True)
def _clean() -> None:
    calllog.reset()


def _add(user: str, tool: str = "get_food_cart", status: str = "ok") -> calllog.Call:
    return calllog.add(
        user, server="food", tool=tool, status=status, duration_ms=12, attempts=1,
        error_class="" if status == "ok" else "SwiggyTimeout",
    )  # fmt: skip


def test_since_returns_only_newer_calls_for_that_user() -> None:
    a1, b1, a2 = _add("a"), _add("b"), _add("a", "update_food_cart")
    calls, latest = calllog.since("a")
    assert [c.seq for c in calls] == [a1.seq, a2.seq]
    assert latest == a2.seq
    assert [c.seq for c in calllog.since("a", a1.seq)[0]] == [a2.seq]
    assert [c.seq for c in calllog.since("b")[0]] == [b1.seq]
    assert calllog.since("nobody") == ([], a2.seq)


def test_the_buffer_is_bounded() -> None:
    for _ in range(calllog.MAX_CALLS + 25):
        _add("a")
    calls, latest = calllog.since("a", limit=10_000)
    assert len(calls) == calllog.MAX_CALLS
    assert latest == calllog.MAX_CALLS + 25
    assert calls[0].seq == 26  # the oldest 25 fell off


def test_a_client_ahead_of_a_restarted_process_starts_over() -> None:
    _add("a")
    calls, latest = calllog.since("a", seq=500)  # the client saw 500 before a restart
    assert [c.seq for c in calls] == [1] and latest == 1


def test_limit_keeps_the_newest() -> None:
    for _ in range(5):
        _add("a")
    assert [c.seq for c in calllog.since("a", limit=2)[0]] == [4, 5]


def test_recorded_fields_carry_no_payload() -> None:
    call = _add("a", status="error")
    assert set(vars(call)) == {
        "seq", "at", "server", "tool", "status", "duration_ms", "attempts", "error_class",
    }  # fmt: skip


# ------------------------------------------------------------------ through the real client


@pytest.fixture
def dev_client(settings: SettingsWrapper, make_user: Callable[[str], User]) -> tuple[Client, User]:
    settings.ROOT_URLCONF = "swiggy.tests.urls_dev"
    settings.DEBUG = True
    user = make_user("panel")
    client = Client()
    client.force_login(user)
    return client, user


def test_client_calls_appear_on_the_endpoint(fake: Fake, dev_client: tuple[Client, User]) -> None:
    client, user = dev_client
    connect(user)
    mcp = SwiggyMcp(user.pk, registry=ToolRegistry())
    drive(mcp.call_tool("food", "get_food_cart", CART_ARGS))
    with pytest.raises(SwiggyClientError):
        drive(mcp.call_tool("food", "get_food_cart", {"addressId": 42}))
    body = client.get("/api/v1/dev/swiggy/calls").json()
    assert body["mode"] == "fake"
    tools = [(c["server"], c["tool"], c["status"]) for c in body["calls"]]
    assert ("food", "get_food_cart", "ok") in tools
    first = body["calls"][-2] if body["calls"][-1]["status"] == "error" else body["calls"][-1]
    assert set(first) == {
        "seq", "at", "server", "tool", "status", "duration_ms", "attempts", "error_class",
    }  # fmt: skip
    # Resuming from last_seq returns nothing new.
    again = client.get(f"/api/v1/dev/swiggy/calls?since={body['last_seq']}").json()
    assert again["calls"] == [] and again["last_seq"] == body["last_seq"]


def test_other_users_calls_are_not_visible(
    fake: Fake, dev_client: tuple[Client, User], make_user: Callable[[str], User]
) -> None:
    client, _ = dev_client
    other = make_user("other")
    connect(other)
    drive(
        SwiggyMcp(other.pk, registry=ToolRegistry()).call_tool("food", "get_food_cart", CART_ARGS)
    )
    assert calllog.since(hash_user_id(other.pk))[0]  # recorded for the other user
    assert client.get("/api/v1/dev/swiggy/calls").json()["calls"] == []


def test_nothing_is_recorded_without_debug(
    fake: Fake, settings: SettingsWrapper, make_user: Callable[[str], User]
) -> None:
    settings.DEBUG = False
    user = make_user("quiet")
    connect(user)
    drive(SwiggyMcp(user.pk, registry=ToolRegistry()).call_tool("food", "get_food_cart", CART_ARGS))
    assert calllog.since(hash_user_id(user.pk)) == ([], 0)


def test_endpoint_is_absent_without_debug(fake: Fake, signed_in: ApiClient) -> None:
    res = signed_in.get("/dev/swiggy/calls")
    assert res.status_code == 404


def test_endpoint_requires_sign_in(dev_client: tuple[Client, User]) -> None:
    assert Client().get("/api/v1/dev/swiggy/calls").status_code == 401
