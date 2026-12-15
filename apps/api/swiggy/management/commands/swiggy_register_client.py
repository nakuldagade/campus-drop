"""Register (DCR) the Swiggy OAuth client for this environment if it does not exist yet."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from swiggy import oauth


class Command(BaseCommand):
    help = "Discover the Swiggy authorization server and register our client once (RFC 7591)."

    def handle(self, *args: Any, **options: Any) -> None:
        client = oauth.get_or_register_client()
        self.stdout.write(f"Client ready for issuer {client.issuer}.")
