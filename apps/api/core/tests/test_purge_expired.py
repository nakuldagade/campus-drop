from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from core.models import AuditEvent, EmailOTP, IdempotencyRecord, User
from core.services import audit

pytestmark = pytest.mark.django_db


def test_purge_expired_applies_retention(user: User) -> None:
    now = timezone.now()
    old_otp = EmailOTP.objects.create(
        email_hash="a", code_hash="c", ip_hash="i", expires_at=now + timedelta(minutes=1)
    )
    EmailOTP.objects.filter(pk=old_otp.pk).update(created_at=now - timedelta(days=2))
    fresh = EmailOTP.objects.create(
        email_hash="b", code_hash="c", ip_hash="i", expires_at=now + timedelta(minutes=5)
    )
    IdempotencyRecord.objects.create(
        user=user,
        key="old",
        method="POST",
        path="/p",
        request_hash="0" * 64,
        expires_at=now - timedelta(seconds=1),
    )
    old_audit = audit.record("auth.login", user=user)
    AuditEvent.objects.filter(pk=old_audit.pk).update(created_at=now - timedelta(days=91))
    kept_audit = audit.record("auth.login", user=user)
    call_command("purge_expired")
    assert list(EmailOTP.objects.all()) == [fresh]
    assert not IdempotencyRecord.objects.exists()
    assert list(AuditEvent.objects.all()) == [kept_audit]
