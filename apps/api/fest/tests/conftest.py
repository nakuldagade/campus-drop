"""Fest fixtures: a campus with coordinates, a live event, and the real fake MCP server."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from campus.models import Campus, Gate, PickupPoint, Section
from core.models import Role, User
from core.testing import ApiClient
from fest.models import (
    FestEvent,
    FestPickupSlot,
    FestScheduleItem,
    FoodCourtItem,
    FoodCourtVendor,
)
from swiggy.tests.conftest import (  # noqa: F401 - fixtures
    Fake,
    _run_sync_mode,
    connect,
    fake,
    fake_server,
    swiggy_settings,
)


@dataclass
class World:
    campus: Campus
    section: Section
    point: PickupPoint
    event: FestEvent
    vendor: FoodCourtVendor
    dosa: FoodCourtItem
    feast: FoodCourtItem
    slot: FestPickupSlot
    user: User
    api: ApiClient

    def student(self, name: str) -> tuple[User, ApiClient]:
        user = User.objects.create_user(
            f"{name}@svkmmumbai.onmicrosoft.com",
            display_name=f"{name.title()} Person",
            section=self.section,
        )
        return user, ApiClient().login(user)

    def staff(self, name: str, role: str) -> ApiClient:
        user, api = self.student(name)
        Role.objects.create(user=user, role=role)
        return api


def build_world() -> World:
    campus = Campus.objects.create(
        code="DJSCE",
        name="SVKM DJSCE (test)",
        latitude=Decimal("19.107200"),
        longitude=Decimal("72.837000"),
    )
    section = Section.objects.create(campus=campus, code="A1", name="Section A1")
    gate = Gate.objects.create(campus=campus, number=1, name="Gate 1")
    point = PickupPoint.objects.create(campus=campus, gate=gate, name="Fest stall")
    now = timezone.now()
    today = timezone.localdate()
    event = FestEvent.objects.create(
        slug="trinity-test",
        name="Trinity (test)",
        campus=campus,
        starts_on=today,
        ends_on=today + timedelta(days=2),
        venue="Campus",
        registration_opens_at=now - timedelta(days=1),
        registration_closes_at=now + timedelta(days=1),
        pass_capacity=100,
    )
    FestScheduleItem.objects.create(
        event=event,
        starts_at=now,
        ends_at=now + timedelta(hours=1),
        title="Opening",
        location="Stage",
    )
    vendor = FoodCourtVendor.objects.create(event=event, name="Dosa stall", pickup_point=point)
    dosa = FoodCourtItem.objects.create(vendor=vendor, name="Dosa", price_paise=9000)
    feast = FoodCourtItem.objects.create(vendor=vendor, name="Feast", price_paise=60000)
    slot = FestPickupSlot.objects.create(
        event=event,
        pickup_point=point,
        starts_at=now + timedelta(hours=2),
        ends_at=now + timedelta(hours=3),
        capacity=10,
    )
    user = User.objects.create_user(
        "asha@svkmmumbai.onmicrosoft.com", display_name="Asha Rao", section=section
    )
    return World(
        campus, section, point, event, vendor, dosa, feast, slot, user, ApiClient().login(user)
    )


@pytest.fixture
def world(db: None) -> World:
    return build_world()


@pytest.fixture
def swiggy_world(fake: Fake, world: World) -> tuple[World, Fake]:  # noqa: F811
    connect(world.user)
    return world, fake


def problem(response: Any) -> str:
    return str(response.json()["type"]).rsplit(":", 1)[-1]
