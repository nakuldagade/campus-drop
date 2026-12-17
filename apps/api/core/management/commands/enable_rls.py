"""Idempotently enable RLS (no policies) on every table in the current schema."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand
from django.db import connection

from core.rls import enable_all


class Command(BaseCommand):
    help = "Enable Row Level Security with no policies on all tables (Postgres only)."

    def handle(self, *args: Any, **options: Any) -> None:
        with connection.schema_editor() as editor:
            enable_all(None, editor)
        self.stdout.write("RLS enabled on all tables.")
