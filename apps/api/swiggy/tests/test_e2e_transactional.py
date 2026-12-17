"""End to end on the real worker-thread run_sync path (django_db(transaction=True)).

connect -> callback -> call_tool -> 401 -> refresh -> rebuilt transport -> retry, asserting every
AuditEvent row carries a correlation id: OAuth rows the request's, MCP rows their own per call.
No tokens, codes or payloads appear in the audit rows.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator

import pytest
import structlog

from core.models import AuditEvent, User
from swiggy import oauth, vault
from swiggy.client import SwiggyMcp
from swiggy.hashing import hash_user_id
from swiggy.models import ConnectionStatus, SwiggyConnection
from swiggy.registry import ToolRegistry
from swiggy.tests.conftest import Fake, connect, drive
from swiggy.tools import food

CAMPUS = "addr-fixture-campus-gate1"


@pytest.fixture
def request_id() -> Iterator[uuid.UUID]:
    """What CorrelationIdMiddleware binds for one request."""
    rid = uuid.uuid4()
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(correlation_id=str(rid))
    yield rid
    structlog.contextvars.clear_contextvars()


def _access(user: User) -> str:
    conn = SwiggyConnection.objects.get(user=user)
    assert conn.access_token_ct is not None
    return vault.decrypt(conn.access_token_ct)


@pytest.mark.django_db(transaction=True)
def test_connect_call_refresh_on_real_run_sync(
    fake: Fake, make_user: Callable[[str], User], request_id: uuid.UUID
) -> None:
    assert oauth.run_sync.__module__ == "swiggy.oauth"  # not the test stand-in
    user = make_user("e2e")
    connect(user)
    conn = SwiggyConnection.objects.get(user=user)
    assert conn.status == ConnectionStatus.ACTIVE

    mcp = SwiggyMcp(user.pk, registry=ToolRegistry())
    page = drive(food.get_addresses(mcp))
    assert CAMPUS in {a.id for a in page.addresses}

    old = _access(user)
    fake.state.expire_access(old)
    cart = drive(food.get_food_cart(mcp, address_id=CAMPUS))  # 401 -> refresh -> retry
    assert cart.is_empty
    assert fake.count("token_refresh") == 1
    new = _access(user)
    assert new != old
    assert fake.state.access_ok(new)

    rows = list(AuditEvent.objects.order_by("created_at"))
    by_event = {(r.event, r.tool): r for r in rows}
    connect_row = by_event[("oauth.connect", "")]
    refresh_row = by_event[("oauth.refresh", "")]
    assert connect_row.correlation_id == request_id
    assert refresh_row.correlation_id == request_id
    assert refresh_row.status == "ok"
    mcp_rows = [r for r in rows if r.event.startswith("mcp.")]
    assert {r.tool for r in mcp_rows} >= {"tools/list", "get_addresses", "get_food_cart"}
    assert all(r.correlation_id is not None for r in rows)
    assert len({r.correlation_id for r in mcp_rows}) == len(mcp_rows)  # one per call
    hashed = hash_user_id(user.pk)
    assert all(r.hashed_user == hashed for r in [*mcp_rows, connect_row, refresh_row])
    for row in rows:
        values = " ".join(str(v) for v in row.__dict__.values())
        assert old not in values
        assert new not in values
