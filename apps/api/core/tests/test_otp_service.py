from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.db import connection
from django.utils import timezone
from freezegun import freeze_time

from core.errors import (
    AccountDisabled,
    EmailDomainNotAllowed,
    EmailUnavailable,
    OtpAttemptsExceeded,
    OtpCooldown,
    OtpInvalid,
    RateLimited,
)
from core.hashing import hash_email, hmac_hex
from core.models import AuditEvent, Consent, EmailOTP, User
from core.services import otp
from core.testing import last_code

EMAIL = "student@svkmmumbai.onmicrosoft.com"
pytestmark = pytest.mark.django_db


def test_start_sends_mail_and_stores_only_hashes() -> None:
    result = otp.start_otp(f"  {EMAIL.upper()} ", "1.2.3.4")
    assert (result.expires_in_seconds, result.resend_after_seconds) == (600, 60)
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [EMAIL]
    row = EmailOTP.objects.get()
    code = last_code()
    assert row.email_hash == hash_email(EMAIL)
    assert code not in (row.code_hash, row.email_hash, row.ip_hash)
    assert len(row.code_hash) == 64
    assert abs((row.expires_at - row.created_at) - timedelta(minutes=10)) < timedelta(seconds=5)


def test_wrong_domain_rejected_before_any_row() -> None:
    with pytest.raises(EmailDomainNotAllowed):
        otp.start_otp("x@gmail.com", "1.2.3.4")
    assert not EmailOTP.objects.exists() and not mail.outbox


def test_resend_cooldown_then_new_code_invalidates_old() -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        otp.start_otp(EMAIL, "1.1.1.1")
        first = last_code()
        clock.tick(timedelta(seconds=30))
        with pytest.raises(OtpCooldown) as exc:
            otp.start_otp(EMAIL, "1.1.1.1")
        assert 0 < (exc.value.retry_after_seconds or 0) <= 30
        clock.tick(timedelta(seconds=31))
        otp.start_otp(EMAIL, "1.1.1.1")
        second = last_code()
        if first != second:
            with pytest.raises(OtpInvalid):
                otp.verify_otp(EMAIL, first)
        user, created = otp.verify_otp(EMAIL, second)
        assert created and user.email == EMAIL


def test_five_per_hour_per_email() -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        for _ in range(5):
            otp.start_otp(EMAIL, "1.1.1.1")
            clock.tick(timedelta(seconds=61))
        with pytest.raises(RateLimited) as exc:
            otp.start_otp(EMAIL, "1.1.1.1")
        assert exc.value.retry_after_seconds and exc.value.retry_after_seconds > 0
        clock.tick(timedelta(hours=1))
        otp.start_otp(EMAIL, "1.1.1.1")


def test_per_ip_limit_is_abuse_level_for_campus_nat() -> None:
    with freeze_time("2026-12-15 10:00:00"):
        for i in range(otp.MAX_STARTS_PER_IP_PER_HOUR):
            EmailOTP.objects.create(
                email_hash=f"h{i}",
                code_hash="c",
                ip_hash=hmac_hex("ip:9.9.9.9"),
                expires_at=timezone.now() + timedelta(minutes=5),
            )
        with pytest.raises(RateLimited):
            otp.start_otp("another@svkmmumbai.onmicrosoft.com", "9.9.9.9")
        otp.start_otp("another@svkmmumbai.onmicrosoft.com", "8.8.8.8")


def test_expiry_after_ten_minutes() -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        otp.start_otp(EMAIL, "1.1.1.1")
        code = last_code()
        clock.tick(timedelta(minutes=10, seconds=1))
        with pytest.raises(OtpInvalid):
            otp.verify_otp(EMAIL, code)


def test_five_wrong_attempts_lock_the_code_even_for_the_right_one() -> None:
    otp.start_otp(EMAIL, "1.1.1.1")
    good = last_code()
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(4):
        with pytest.raises(OtpInvalid):
            otp.verify_otp(EMAIL, wrong)
    with pytest.raises(OtpAttemptsExceeded):
        otp.verify_otp(EMAIL, wrong)
    with pytest.raises(OtpAttemptsExceeded):
        otp.verify_otp(EMAIL, good)
    assert EmailOTP.objects.get().attempts == 5
    assert not User.objects.exists()


def test_code_is_single_use_and_signup_writes_initial_consents() -> None:
    otp.start_otp(EMAIL, "1.1.1.1")
    code = last_code()
    user, created = otp.verify_otp(EMAIL, code)
    assert created
    consents = {c.purpose: c.granted for c in Consent.objects.filter(user=user)}
    assert consents == {"essential": True, "analytics": False}
    assert AuditEvent.objects.filter(event="auth.login", status="ok").count() == 1
    with pytest.raises(OtpInvalid):
        otp.verify_otp(EMAIL, code)


def test_second_login_does_not_duplicate_user_or_consents() -> None:
    with freeze_time("2026-12-15 10:00:00") as clock:
        otp.start_otp(EMAIL, "1.1.1.1")
        first, _ = otp.verify_otp(EMAIL, last_code())
        clock.tick(timedelta(minutes=2))
        otp.start_otp(EMAIL, "1.1.1.1")
        second, created = otp.verify_otp(EMAIL, last_code())
    assert not created and first.pk == second.pk
    assert Consent.objects.filter(user=first).count() == 2


def test_disabled_account_cannot_sign_in() -> None:
    User.objects.create_user(EMAIL, is_active=False)
    otp.start_otp(EMAIL, "1.1.1.1")
    with pytest.raises(AccountDisabled):
        otp.verify_otp(EMAIL, last_code())


def test_unknown_email_is_generic_invalid() -> None:
    with pytest.raises(OtpInvalid):
        otp.verify_otp(EMAIL, "123456")


def test_mail_failure_returns_503_and_does_not_burn_quota() -> None:
    with mock.patch("core.services.otp.send_mail", side_effect=OSError("smtp down")):
        with pytest.raises(EmailUnavailable):
            otp.start_otp(EMAIL, "1.1.1.1")
    assert not EmailOTP.objects.exists()
    otp.start_otp(EMAIL, "1.1.1.1")  # no cooldown left behind


def test_otp_row_expires_in_the_future_only() -> None:
    otp.start_otp(EMAIL, "1.1.1.1")
    assert EmailOTP.objects.get().expires_at > timezone.now()


def test_start_mails_after_commit_and_failure_leaves_no_usable_code() -> None:
    """SMTP runs outside the transaction; a failed send deletes the row so nothing is guessable."""
    seen: list[bool] = []

    def failing(*args: object, **kwargs: object) -> None:
        seen.append(len(connection.savepoint_ids))
        assert EmailOTP.objects.count() == 1  # committed row is visible before the send
        raise OSError("smtp down")

    otp.start_otp(EMAIL, "1.1.1.1")
    old = last_code()
    with freeze_time(timezone.now() + timedelta(seconds=61)):
        with mock.patch("core.services.otp.send_mail", side_effect=failing):
            with pytest.raises(EmailUnavailable):
                otp.start_otp(EMAIL, "1.1.1.1")
    # pytest-django wraps the test in a transaction; the service's own atomic block (a
    # savepoint here) must already be closed when the mail goes out.
    assert seen == [0]
    assert (
        EmailOTP.objects.filter(consumed_at__isnull=True, invalidated_at__isnull=True).count() == 0
    )
    with pytest.raises(OtpInvalid):
        otp.verify_otp(EMAIL, old)  # earlier code was superseded; documented behaviour
