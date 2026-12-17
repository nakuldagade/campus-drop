"""Retention job (run daily): OTP 1 day, idempotency 24 h, audit 90 days, OAuth state 1 day,
expired sessions (and their user-session index rows), revoked Swiggy connection metadata."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import AuditEvent, EmailOTP, IdempotencyRecord, UserSession
from core.services import copilot_bridge, drop_bridge, fest_bridge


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
        oauth_state = apps.get_model("swiggy.OAuthState")
        counts["oauth_state"] = oauth_state.objects.filter(
            created_at__lt=now - timedelta(days=1)
        ).delete()[0]
        connection = apps.get_model("swiggy.SwiggyConnection")
        counts["revoked_connection"] = connection.objects.filter(
            status="revoked",
            revoked_at__lt=now - timedelta(days=settings.REVOKED_CONNECTION_RETENTION_DAYS),
        ).delete()[0]
        counts["user_session"] = UserSession.objects.filter(
            created_at__lt=now - timedelta(seconds=settings.SESSION_COOKIE_AGE)
        ).delete()[0]
        counts.update(drop_bridge.purge(now))
        counts.update(copilot_bridge.purge(now))
        counts.update(fest_bridge.purge(now))
        call_command("clearsessions")
        self.stdout.write(f"purged {counts}")
