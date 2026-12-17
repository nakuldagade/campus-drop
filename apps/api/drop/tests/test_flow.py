"""One full COD journey over HTTP against the fake MCP, plus discovery."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from drop.models import GroupRoom, Order, RoomStatus
from drop.tests.conftest import ADDRESS, RESTAURANT, VEG, World

pytestmark = pytest.mark.django_db


def test_discovery(world: World) -> None:
    api = world.host_api
    addresses = api.get("/swiggy/addresses")
    assert addresses.status_code == 200, addresses.content
    rows = {a["id"]: a for a in addresses.json()["addresses"]}
    assert rows[ADDRESS]["near_campus"] is True
    assert rows["addr-fixture-home"]["near_campus"] is False
    assert addresses.json()["campus_hint"]

    found = api.get(f"/restaurants?q=Fixture&address_id={ADDRESS}")
    assert found.status_code == 200, found.content
    assert RESTAURANT in {r["id"] for r in found.json()["restaurants"]}
    assert found.json()["powered_by_swiggy"] is True

    menu = api.get(f"/restaurants/{RESTAURANT}/menu?address_id={ADDRESS}")
    assert menu.status_code == 200, menu.content
    items = {i["id"]: i for c in menu.json()["categories"] for i in c["items"]}
    assert items[VEG]["price_paise"] == 19900
    assert items["item-fx-chk-biryani"]["orderable"] is False

    search = api.get(f"/menu/search?q=Paneer&address_id={ADDRESS}&restaurant_id={RESTAURANT}")
    assert search.status_code == 200, search.content
    assert search.json()["items"]


def test_no_saved_address_is_an_empty_list(world: World) -> None:
    world.fake.state.arm("mcp", "no_saved_address", tool="get_addresses")
    response = world.host_api.get("/swiggy/addresses")
    assert response.status_code == 200, response.content
    assert response.json()["addresses"] == []


def test_not_connected_member_gets_problem(world: World) -> None:
    response = world.member_api.get("/swiggy/addresses")
    assert response.status_code == 409, response.content


def test_cod_journey(world: World, marshal_api) -> None:
    host, member = world.host_api, world.member_api
    room = world.room_with_lines()
    code = room["code"]
    assert room["estimate"]["items_total_paise"] == 41800

    preview = world.member_api.get(f"/rooms/{code}")
    assert preview.status_code == 200, preview.content
    room_menu = member.get(f"/rooms/{code}/menu")
    assert room_menu.status_code == 200, room_menu.content
    assert member.get(f"/rooms/{code}/menu?q=Gulab").status_code == 200

    current = host.get(f"/rooms/{code}/state")
    assert current.status_code == 200
    version = current["X-Room-Version"]
    unchanged = host.get(f"/rooms/{code}/state?since={version}")
    assert unchanged.status_code == 204
    assert unchanged["X-Room-Version"] == version

    assert member.post(f"/rooms/{code}/lock").status_code == 403
    assert host.post(f"/rooms/{code}/lock").status_code == 200
    synced = host.post(f"/rooms/{code}/sync", {"replace_swiggy_cart_ack": True})
    assert synced.status_code == 200, synced.content
    assert synced.json()["status"] == RoomStatus.SYNCED

    coupons = host.get(f"/rooms/{code}/coupons?payment_method=COD")
    assert coupons.status_code == 200, coupons.content
    applicable = [c for c in coupons.json()["coupons"] if c.get("applicable")]
    if applicable:
        applied = host.post(
            f"/rooms/{code}/coupon", {"code": applicable[0]["code"], "payment_method": "COD"}
        )
        assert applied.status_code == 200, applied.content
        removed = host.post(f"/rooms/{code}/coupon", {"code": None, "payment_method": "COD"})
        assert removed.status_code == 200, removed.content

    options = host.get(f"/rooms/{code}/payment-options")
    assert options.status_code == 200, options.content
    assert options.json()["any_available"] is True

    state = host.get(f"/rooms/{code}/state").json()
    confirmation = world.confirm(state)
    assert confirmation.status_code == 201, confirmation.content
    token = confirmation.json()["confirmation_token"]
    placed = world.place(code, token)
    assert placed.status_code == 201, placed.content
    order_id = placed.json()["order_id"]
    assert placed.json()["payment"] is None
    replay = world.place(code, token)
    assert replay.status_code == 201
    assert replay.json()["order_id"] == order_id
    assert world.fake.count("tool:place_food_order") <= 1
    again = world.place(code, token, key="place-2")
    assert again.status_code == 409, again.content

    order = member.get(f"/orders/{order_id}")
    assert order.status_code == 200, order.content
    pickup = order.json()["pickup"]["code"]
    assert len(pickup) == 4
    assert order.json()["swiggy_order_ref"] is None
    assert host.get(f"/orders/{order_id}").json()["swiggy_order_ref"]

    tracked = host.get(f"/orders/{order_id}/track")
    assert tracked.status_code == 200, tracked.content
    assert tracked.json()["cached"] is False
    assert tracked.json()["next_poll_after_ms"] >= 10000
    assert member.get(f"/orders/{order_id}/track").json()["cached"] is True

    split = member.get(f"/orders/{order_id}/split")
    assert split.status_code == 200, split.content
    body = split.json()
    assert sum(e["amount_due_paise"] for e in body["entries"]) == body["to_pay_paise"]
    assert all(e["upi_link"] is None for e in body["entries"])
    mine = next(e for e in body["entries"] if not e["is_host"])
    vpa = host.http.put(
        f"/api/v1/orders/{order_id}/split/host-vpa",
        data={"vpa": "fixture@upi"},
        content_type="application/json",
        headers={"X-CSRFToken": host.csrf_token or ""},
    )
    assert vpa.status_code == 204, vpa.content
    links = [e["upi_link"] for e in member.get(f"/orders/{order_id}/split").json()["entries"]]
    assert any(link and link.startswith("upi://pay?pa=fixture@upi&") for link in links)
    mark = f"/orders/{order_id}/split/{mine['member_id']}/mark-paid"
    assert member.post(mark).status_code == 200
    assert member.post(mark).status_code == 409
    assert host.post(mark).status_code == 200

    assert member.get("/marshal/queue").status_code == 403
    queue = marshal_api.get(f"/marshal/queue?drop_id={world.drop.pk}")
    assert queue.status_code == 200, queue.content
    assert queue.json()["orders"][0]["item_count"] == 2
    assert queue.json()["orders"][0]["member_count"] == 2
    wrong = "0000" if pickup != "0000" else "1111"
    bad = marshal_api.post("/marshal/handover", {"drop_id": str(world.drop.pk), "code": wrong})
    assert bad.status_code == 400, bad.content
    assert bad.json()["attempts_remaining"] == 9
    good = marshal_api.post("/marshal/handover", {"drop_id": str(world.drop.pk), "code": pickup})
    assert good.status_code == 200, good.content
    assert good.json()["item_count"] == 2
    twice = marshal_api.post("/marshal/handover", {"drop_id": str(world.drop.pk), "code": pickup})
    assert twice.status_code == 409, twice.content
    assert member.get(f"/orders/{order_id}").json()["pickup"]["code"] is None
    assert host.get(f"/orders/{order_id}/track").json()["cached"] is True

    mine_rooms = member.get("/rooms/mine")
    assert mine_rooms.json()["rooms"], mine_rooms.content
    assert Order.objects.get(pk=order_id).handed_over_by is not None


def test_handover_attempt_limit(world: World, marshal_api) -> None:
    body = {"drop_id": str(world.drop.pk), "code": "4821"}
    for _ in range(10):
        assert marshal_api.post("/marshal/handover", body).status_code == 400
    limited = marshal_api.post("/marshal/handover", body)
    assert limited.status_code == 429, limited.content
    assert "Retry-After" in limited


def test_create_requires_idempotency_key(world: World) -> None:
    response = world.host_api.post(
        "/rooms",
        {
            "drop_id": str(world.drop.pk),
            "restaurant_id": RESTAURANT,
            "address_id": ADDRESS,
            "replace_swiggy_cart_ack": True,
        },
    )
    assert response.status_code == 428, response.content


def test_lines_need_current_version_and_cap(world: World) -> None:
    room = world.create_room()
    code, me = room["code"], room["me"]["member_id"]
    stale = world.put_lines(world.host_api, code, me, [(VEG, 1)], room["version"] + 5)
    assert stale.status_code == 412, stale.content
    over = world.put_lines(world.host_api, code, me, [(VEG, 6)], room["version"])
    assert over.status_code in {409, 422}, over.content
    missing = world.put_lines(world.host_api, code, me, [("item-nope", 1)], room["version"])
    assert missing.status_code in {409, 422}, missing.content


def test_cutoff_locks_lazily_and_cancel(world: World) -> None:
    room = world.create_room()
    code = room["code"]
    type(world.drop).objects.filter(pk=world.drop.pk).update(
        cutoff_at=timezone.now() - timedelta(minutes=1)
    )
    assert world.host_api.get(f"/rooms/{code}/state").json()["status"] == RoomStatus.LOCKED
    cancelled = world.host_api.post(f"/rooms/{code}/cancel")
    assert cancelled.status_code == 200, cancelled.content
    assert GroupRoom.objects.get(invite_code=code).status == RoomStatus.CANCELLED
