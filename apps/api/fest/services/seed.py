"""Idempotent DEMO fest data: Trinity 2027. Run after campus.services.seed.seed_demo."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from campus.models import Campus, Gate, PickupPoint, Section
from core.models import Role, RoleName, User
from fest.models import (
    FestEvent,
    FestPickupSlot,
    FestScheduleItem,
    FoodCourtItem,
    FoodCourtVendor,
)

IST = ZoneInfo("Asia/Kolkata")
SLUG = "trinity-2027"
DAYS = [date(2027, 3, d) for d in (17, 18, 19)]
VOLUNTEER = "volunteer1@example.edu"
VENDORS: dict[str, list[tuple[str, int, bool]]] = {
    "Demo Chaat Cart": [("Pani puri", 4000, True), ("Sev puri", 5000, True)],
    "Demo Dosa Stall": [("Masala dosa", 9000, True), ("Idli plate", 6000, True)],
    "Demo Roll Counter": [("Paneer roll", 12000, True), ("Egg roll", 9000, False)],
    "Demo Drinks Bar": [("Cold coffee", 7000, True), ("Lime soda", 4000, True)],
}


@transaction.atomic
def seed_fest(campus_code: str = "DJSCE") -> dict[str, Any]:
    campus = Campus.objects.get(code=campus_code)
    event, _ = FestEvent.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Trinity 2027 (demo)",
            "campus": campus,
            "starts_on": DAYS[0],
            "ends_on": DAYS[-1],
            "venue": "DJSCE campus",
            "registration_opens_at": timezone.now(),
            "registration_closes_at": datetime(2027, 3, 19, 18, tzinfo=IST),
            "pass_capacity": 1000,
        },
    )
    gate, _ = Gate.objects.get_or_create(campus=campus, number=1, defaults={"name": "Gate 1"})
    point, _ = PickupPoint.objects.get_or_create(
        campus=campus, name="Fest food court", defaults={"gate": gate}
    )
    for day in DAYS:
        for hour, title in ((10, "Demo: opening ceremony"), (17, "Demo: band night")):
            start = datetime(day.year, day.month, day.day, hour, tzinfo=IST)
            FestScheduleItem.objects.get_or_create(
                event=event,
                starts_at=start,
                title=title,
                defaults={"ends_at": start + timedelta(hours=2), "location": "Main stage"},
            )
        first = datetime(day.year, day.month, day.day, 12, tzinfo=IST)
        for i in range(16):  # 12:00 to 20:00 in 30-minute slots
            start = first + timedelta(minutes=30 * i)
            FestPickupSlot.objects.get_or_create(
                event=event,
                pickup_point=point,
                starts_at=start,
                defaults={"ends_at": start + timedelta(minutes=30), "capacity": 40},
            )
    for name, items in VENDORS.items():
        vendor, _ = FoodCourtVendor.objects.get_or_create(
            event=event, name=name, defaults={"description": "Demo vendor", "pickup_point": point}
        )
        for item, price, veg in items:
            FoodCourtItem.objects.get_or_create(
                vendor=vendor, name=item, defaults={"price_paise": price, "is_veg": veg}
            )
    user, created = User.objects.get_or_create(
        email=VOLUNTEER,
        defaults={
            "display_name": "Demo Volunteer",
            "section": Section.objects.filter(campus=campus).order_by("code").first(),
        },
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    Role.objects.get_or_create(user=user, role=RoleName.VOLUNTEER)
    return {"fest_event": event.slug}
