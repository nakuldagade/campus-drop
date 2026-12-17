"""Re-encrypt every Swiggy ciphertext column under the newest FERNET_KEYS key (ADR 0004 §7).

Run after prepending a new key. Remove a retired key only after this command succeeds.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from swiggy import vault
from swiggy.models import OAuthState, SwiggyConnection, SwiggyOAuthClient

COLUMNS: tuple[tuple[Any, tuple[str, ...]], ...] = (
    (SwiggyConnection, ("access_token_ct", "refresh_token_ct")),
    (SwiggyOAuthClient, ("client_secret_ct",)),
    (OAuthState, ("code_verifier_ct",)),
)


class Command(BaseCommand):
    help = "Rotate Swiggy vault ciphertexts to the newest Fernet key."

    def handle(self, *args: Any, **options: Any) -> None:
        total = 0
        try:
            with transaction.atomic():
                for model, fields in COLUMNS:
                    for row in model.objects.select_for_update().iterator(chunk_size=200):
                        changed = []
                        for name in fields:
                            value = getattr(row, name)
                            if value is not None:
                                setattr(row, name, vault.rotate(value))
                                changed.append(name)
                        if changed:
                            row.save(update_fields=changed)
                            total += 1
        except vault.VaultError as exc:
            raise CommandError("A ciphertext could not be decrypted with any key.") from exc
        self.stdout.write(f"Rotated {total} row(s).")
