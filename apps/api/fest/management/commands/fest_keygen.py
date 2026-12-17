"""Print a new FEST_PASS_SIGNING_KEYS entry to stdout. Never logs it."""

from __future__ import annotations

import secrets
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from fest.services.keys import b64


class Command(BaseCommand):
    help = "Generate a Fest pass signing key line (kid:seed)."
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--kid", default="")

    def handle(self, *args: Any, **options: Any) -> None:
        kid = options["kid"] or f"fk{secrets.token_hex(3)}"
        self.stdout.write(f"{kid}:{b64(secrets.token_bytes(32))}")
