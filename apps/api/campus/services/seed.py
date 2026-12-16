"""Idempotent demo seed. DEV ONLY: the command refuses to run when DEBUG is False."""

from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction

from campus.models import BreakSlot, Campus, Gate, PickupPoint, Section
from campus.services.drops import campus_today, ensure_windows
from core.models import Role, RoleName, User

DEMO_SECTIONS = "ABCDEF"
# Staggered lunch breaks, Mon-Fri. Section index shifts the start by 15 minutes from 11:30.
BASE_MINUTES = 11 * 60 + 30
BREAK_LENGTH = 30
MARSHALS = ["marshal1@example.edu", "marshal2@example.edu"]
STUDENTS = [f"student{i}@example.edu" for i in range(1, 7)]


def _hm(total: int) -> time:
    return time(total // 60, total % 60)


@transaction.atomic
def seed_demo() -> dict[str, Any]:
    campus, _ = Campus.objects.update_or_create(
        code="DJSCE",
        defaults={
            "name": "SVKM DJSCE, Mumbai",
            "is_demo": True,
            # Approximate public coordinates: the team verifies them in admin (M1 plan, Q2).
            "latitude": Decimal("19.107200"),
            "longitude": Decimal("72.837000"),
        },
    )
    gates = {
        n: Gate.objects.update_or_create(campus=campus, number=n, defaults={"name": f"Gate {n}"})[0]
        for n in (1, 2, 3)
    }
    PickupPoint.objects.update_or_create(
        campus=campus,
        name="Gate 1 pickup",
        defaults={"gate": gates[1], "is_active": True},
    )
    sections: list[Section] = []
    for idx, letter in enumerate(DEMO_SECTIONS):
        section, _ = Section.objects.update_or_create(
            campus=campus,
            code=f"DEMO-{letter}",
            defaults={"name": f"Demo Section {letter}", "is_demo": True, "is_active": True},
        )
        sections.append(section)
        start = BASE_MINUTES + idx * 15
        for weekday in range(5):
            BreakSlot.objects.update_or_create(
                section=section,
                weekday=weekday,
                start_time=_hm(start),
                defaults={"end_time": _hm(start + BREAK_LENGTH)},
            )
    for email in MARSHALS:
        user = _demo_user(email, f"Demo Marshal {email[7]}", sections[0])
        Role.objects.get_or_create(user=user, role=RoleName.MARSHAL)
    for i, email in enumerate(STUDENTS):
        _demo_user(email, f"Demo Student {i + 1}", sections[i % len(sections)])
    today = campus_today(campus)
    windows = sum(len(ensure_windows(campus, today + timedelta(days=d))) for d in range(8))
    return {
        "campus": campus.code,
        "sections": len(sections),
        "users": len(MARSHALS + STUDENTS),
        "windows": windows,
    }


def _demo_user(email: str, name: str, section: Section) -> User:
    user, created = User.objects.get_or_create(
        email=email, defaults={"display_name": name, "section": section}
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user
