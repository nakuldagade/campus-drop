"""Look up (never re-send) placements whose outcome is unknown (ADR 0012). Cron-safe."""

from __future__ import annotations

from typing import Any

from asgiref.sync import async_to_sync
from django.core.management.base import BaseCommand

from drop.services import maintenance


class Command(BaseCommand):
    help = "Reconcile PLACING orders by lookup only."

    def handle(self, *args: Any, **options: Any) -> None:
        checked = async_to_sync(maintenance.reconcile_all)()
        self.stdout.write(f"checked {checked} placements")
