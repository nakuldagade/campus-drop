"""Lock DRAFT rooms whose drop has reached its cut-off (ADR 0013). Safe to run every minute."""

from __future__ import annotations

from typing import Any

from asgiref.sync import async_to_sync
from django.core.management.base import BaseCommand

from drop.services import maintenance


class Command(BaseCommand):
    help = "Lock due rooms. With --sync, also sync each to its host's Swiggy cart."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--sync", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        locked = maintenance.lock_due()
        synced = 0
        if options["sync"]:
            synced = async_to_sync(maintenance.sync_locked)(locked)
        self.stdout.write(f"locked {len(locked)} rooms, synced {synced}")
