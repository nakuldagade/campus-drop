"""Create drop windows for the next N days (idempotent)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand

from campus.models import Campus
from campus.services.drops import campus_today, ensure_windows


class Command(BaseCommand):
    help = "Generate drop windows for every campus for the next N days (default 7)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--days", type=int, default=7)

    def handle(self, *args: Any, **options: Any) -> None:
        total = 0
        for campus in Campus.objects.all():
            today = campus_today(campus)
            for offset in range(max(int(options["days"]), 1)):
                total += len(ensure_windows(campus, today + timedelta(days=offset)))
        self.stdout.write(f"{total} drop windows present")
