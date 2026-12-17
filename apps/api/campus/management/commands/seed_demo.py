from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from campus.services.seed import seed_demo
from fest.services.seed import seed_fest


class Command(BaseCommand):
    help = "Seed DEMO campus data (DJSCE, gates, demo sections, demo users). Dev only; idempotent."

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("seed_demo refuses to run when DEBUG is False.")
        result = seed_demo()
        result |= seed_fest()
        self.stdout.write(self.style.SUCCESS(f"Seeded demo data: {result}"))
