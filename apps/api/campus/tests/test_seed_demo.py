import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from campus.models import BreakSlot, Campus, Gate, PickupPoint, Section
from core.models import Role, User

pytestmark = pytest.mark.django_db


def test_seed_refuses_when_not_debug(settings) -> None:
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not Campus.objects.exists()


def test_seed_creates_demo_data_and_is_idempotent(settings) -> None:
    settings.DEBUG = True
    call_command("seed_demo")
    snapshot = (
        Campus.objects.count(),
        Gate.objects.count(),
        PickupPoint.objects.count(),
        Section.objects.count(),
        BreakSlot.objects.count(),
        User.objects.count(),
        Role.objects.count(),
    )
    assert snapshot == (1, 3, 2, 6, 30, 9, 3)  # includes the fest court and volunteer
    call_command("seed_demo")
    again = (
        Campus.objects.count(),
        Gate.objects.count(),
        PickupPoint.objects.count(),
        Section.objects.count(),
        BreakSlot.objects.count(),
        User.objects.count(),
        Role.objects.count(),
    )
    assert again == snapshot
    pickup = PickupPoint.objects.exclude(name="Fest food court").get()
    assert pickup.gate.number == 1 and pickup.gate.campus_id == pickup.campus_id


def test_seeded_sections_are_flagged_demo_with_staggered_breaks(settings) -> None:
    settings.DEBUG = True
    call_command("seed_demo")
    sections = Section.objects.order_by("code")
    assert [s.code for s in sections] == [f"DEMO-{c}" for c in "ABCDEF"]
    assert all(s.is_demo and s.name.startswith("Demo Section") for s in sections)
    starts = {s.code: s.break_slots.filter(weekday=0).get().start_time for s in sections}
    assert len(set(starts.values())) == 6
    assert set(BreakSlot.objects.values_list("weekday", flat=True)) == {0, 1, 2, 3, 4}
    assert Campus.objects.get().is_demo


def test_demo_users_use_example_edu_and_marshals_have_role(settings) -> None:
    settings.DEBUG = True
    call_command("seed_demo")
    assert all(u.email.endswith("@example.edu") for u in User.objects.all())
    assert set(Role.objects.values_list("user__email", flat=True)) == {
        "marshal1@example.edu",
        "marshal2@example.edu",
        "volunteer1@example.edu",
    }
    assert all(not u.has_usable_password() for u in User.objects.all())


def test_pickup_point_clean_rejects_gate_from_another_campus() -> None:
    from django.core.exceptions import ValidationError

    a = Campus.objects.create(code="A", name="A")
    b = Campus.objects.create(code="B", name="B")
    gate = Gate.objects.create(campus=b, number=1, name="G")
    with pytest.raises(ValidationError):
        PickupPoint(campus=a, gate=gate, name="P").clean()


def test_break_slot_constraints() -> None:
    from django.db import IntegrityError, transaction

    s = Section.objects.create(campus=Campus.objects.create(code="C", name="C"), code="S", name="S")
    with pytest.raises(IntegrityError), transaction.atomic():
        BreakSlot.objects.create(section=s, weekday=7, start_time="10:00", end_time="11:00")
    with pytest.raises(IntegrityError), transaction.atomic():
        BreakSlot.objects.create(section=s, weekday=1, start_time="11:00", end_time="10:00")
    with pytest.raises(IntegrityError), transaction.atomic():
        Gate.objects.create(campus=s.campus, number=0, name="zero")
