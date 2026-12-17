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


def test_purge_expired_drops_old_revoked_connections_and_stale_session_index(user: User) -> None:
    from django.contrib.sessions.models import Session

    from core.models import UserSession
    from swiggy.models import SwiggyConnection, SwiggyOAuthClient

    now = timezone.now()
    client = SwiggyOAuthClient.objects.create(
        issuer="https://x.test",
        client_id="c",
        redirect_uri="http://localhost/cb",
        registered_at=now,
    )
    other = User.objects.create_user("o2@svkmmumbai.onmicrosoft.com")
    SwiggyConnection.objects.create(
        user=user,
        oauth_client=client,
        status="revoked",
        revoked_at=now - timedelta(days=31),
        connected_at=now - timedelta(days=40),
    )
    SwiggyConnection.objects.create(
        user=other,
        oauth_client=client,
        status="revoked",
        revoked_at=now - timedelta(days=1),
        connected_at=now - timedelta(days=40),
    )
    old = UserSession.objects.create(user=user, session_key="old")
    UserSession.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=30))
    UserSession.objects.create(user=user, session_key="new")
    Session.objects.create(
        session_key="expired", session_data="x", expire_date=now - timedelta(days=1)
    )
    call_command("purge_expired")
    assert list(SwiggyConnection.objects.values_list("user_id", flat=True)) == [other.pk]
    assert list(UserSession.objects.values_list("session_key", flat=True)) == ["new"]
    assert not Session.objects.filter(session_key="expired").exists()
