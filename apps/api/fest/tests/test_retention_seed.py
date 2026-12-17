"""Export, purge and the demo seed."""

from datetime import timedelta

from django.utils import timezone

from campus.services.seed import seed_demo
from core.services import account
from fest.models import FestEvent, FestPass, FestPreorder, FoodCourtVendor
from fest.services import retention
from fest.services.seed import seed_fest
from fest.tests.conftest import World


def test_export_and_purge(world: World) -> None:
    world.api.post("/fest/events/trinity-test/pass")
    world.api.post(
        "/fest/preorders",
        {
            "vendor_id": str(world.vendor.pk),
            "slot_id": str(world.slot.pk),
            "lines": [{"item_id": str(world.dosa.pk), "quantity": 1}],
        },
        **{"Idempotency-Key": "k1"},
    )
    data = world.api.get("/me/export").json()["fest"]
    assert data["preorders"][0]["items"] == ["1 x Dosa"]
    assert "qr_payload" not in data["passes"][0]
    assert account.export_user(world.user)["fest"]["scenes_orders"] == []
    retention.purge_expired()
    assert FestPass.objects.count() == 1
    retention.purge_expired(timezone.now() + timedelta(days=120))
    assert (FestPass.objects.count(), FestPreorder.objects.count()) == (0, 0)


def test_seed_is_idempotent(db: None) -> None:
    seed_demo()
    seed_fest()
    assert seed_fest() == {"fest_event": "trinity-2027"}
    event = FestEvent.objects.get()
    assert event.slots.count() == 48
    assert FoodCourtVendor.objects.count() == 4
