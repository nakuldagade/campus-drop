"""Retention job (run daily): OTP 1 day, idempotency 24 h, audit 90 days, OAuth state 1 day."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.apps import apps
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import AuditEvent, EmailOTP, IdempotencyRecord


class Command(BaseCommand):
    help = "Delete expired OTPs, idempotency records, audit events and OAuth state rows."

    def handle(self, *args: Any, **options: Any) -> None:
        now = timezone.now()
        counts = {
            "email_otp": EmailOTP.objects.filter(created_at__lt=now - timedelta(days=1)).delete()[
                0
            ],
            "idempotency": IdempotencyRecord.objects.filter(expires_at__lt=now).delete()[0],
            "audit": AuditEvent.objects.filter(created_at__lt=now - timedelta(days=90)).delete()[0],
        }
        try:
            state = apps.get_model("swiggy.OAuthState")  # type: ignore[misc,unused-ignore]
        except LookupError:
            pass
        else:
            counts["oauth_state"] = state.objects.filter(
                created_at__lt=now - timedelta(days=1)
            ).delete()[0]
        self.stdout.write(f"purged {counts}")
