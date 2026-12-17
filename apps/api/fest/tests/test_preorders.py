from datetime import timedelta
from typing import Any

from django.utils import timezone

from core.models import RoleName
from core.testing import ApiClient
from fest.models import FestPickupSlot, FestPreorder, FoodCourtItem
from fest.tests.conftest import World, problem


def order(
    world: World, api: ApiClient, key: str, *, item: FoodCourtItem | None = None, qty: int = 2
) -> Any:
    body = {
        "vendor_id": str(world.vendor.pk),
        "slot_id": str(world.slot.pk),
        "lines": [{"item_id": str((item or world.dosa).pk), "quantity": qty}],
    }
    return api.post("/fest/preorders", body, **{"Idempotency-Key": key})


def test_vendors_and_preorder_use_server_prices(world: World) -> None:
    listing = world.api.get("/fest/vendors").json()
    assert listing["label"].startswith("Fest food court. Not a Swiggy order.")
    assert listing["slots"][0]["remaining"] == 10
    first = order(world, world.api, "k1")
    assert first.status_code == 201, first.content
    body = first.json()
    assert body["total_paise"] == 18000
    assert len(body["pickup_code"]) == 4
    assert order(world, world.api, "k1").json()["id"] == body["id"]  # replay
    assert FestPreorder.objects.count() == 1
    mine = world.api.get("/fest/preorders/me").json()["preorders"]
    assert mine[0]["pickup_code"] == body["pickup_code"]
    no_key = world.api.post(
        "/fest/preorders",
        {
            "vendor_id": str(world.vendor.pk),
            "slot_id": str(world.slot.pk),
            "lines": [{"item_id": str(world.dosa.pk), "quantity": 1}],
        },
    )
    assert problem(no_key) == "precondition-required"


def test_limits(world: World) -> None:
    assert problem(order(world, world.api, "cap", item=world.feast)) == "cart-cap-exceeded"
    for n in range(3):
        assert order(world, world.api, f"k{n}").status_code == 201
    assert problem(order(world, world.api, "k4")) == "preorder-limit"
    _, other = world.student("ben")
    FestPickupSlot.objects.filter(pk=world.slot.pk).update(capacity=3)
    assert problem(order(world, other, "full")) == "slot-full"
    FestPickupSlot.objects.filter(pk=world.slot.pk).update(
        capacity=10, starts_at=timezone.now() + timedelta(minutes=10)
    )
    assert problem(order(world, other, "late")) == "slot-closed"
    world.dosa.is_available = False
    world.dosa.save()
    assert problem(order(world, other, "gone")) == "vendor-closed"


def test_cancel_frees_the_place(world: World) -> None:
    created = order(world, world.api, "k1").json()
    _, other = world.student("ben")
    path = f"/fest/preorders/{created['id']}/cancel"
    assert other.post(path).status_code == 404
    cancelled = world.api.post(path).json()
    assert (cancelled["status"], cancelled["pickup_code"]) == ("cancelled", None)
    assert problem(world.api.post(path)) == "preorder-not-active"
    world.slot.refresh_from_db()
    assert world.slot.booked == 0


def test_marshal_handover(world: World) -> None:
    code = order(world, world.api, "k1").json()["pickup_code"]
    queue_path = f"/fest/marshal/queue?slot_id={world.slot.pk}"
    assert problem(world.api.get(queue_path)) == "forbidden"
    marshal = world.staff("mar", RoleName.MARSHAL)
    queue = marshal.get(queue_path).json()
    assert queue["counts"] == {"placed": 1, "collected": 0}
    assert "pickup_code" not in queue["preorders"][0]

    def hand(value: str) -> Any:
        return marshal.post(
            "/fest/marshal/handover", {"slot_id": str(world.slot.pk), "code": value}
        )

    wrong = "4821" if code != "4821" else "5932"
    assert problem(hand(wrong)) == "pickup-code-invalid"
    done = hand(code)
    assert done.status_code == 200, done.content
    assert done.json()["status"] == "collected"
    assert problem(hand(code)) == "already-handed-over"
    for _ in range(8):
        hand(wrong)
    assert problem(hand(wrong)) == "pickup-attempts-exceeded"
