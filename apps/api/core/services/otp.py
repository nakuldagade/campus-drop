"""Email OTP: issue and verify 6-digit codes (ADR 0002). No HTTP code here.

Codes are stored as HMAC(otp_id || code); emails only as HMAC(email). Neither is ever logged.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import timedelta

import structlog
from django.conf import settings
from django.core.mail import send_mail
from django.db import connection, transaction
from django.utils import timezone

from core.errors import (
    AccountDisabled,
    EmailUnavailable,
    OtpAttemptsExceeded,
    OtpCooldown,
    OtpInvalid,
    RateLimited,
)
from core.hashing import constant_time_equal, hash_email, hmac_hex
from core.models import AuditStatus, Consent, ConsentPurpose, EmailOTP, User
from core.services import audit
from core.services.emails import ensure_allowed, normalize_email

logger = structlog.get_logger(__name__)

OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
MAX_STARTS_PER_EMAIL_PER_HOUR = 5
# Per-IP is abuse-level only (students share campus NAT); per-email limits are the real control.
MAX_STARTS_PER_IP_PER_HOUR = 200


@dataclass(frozen=True)
class OtpStarted:
    expires_in_seconds: int = int(OTP_TTL.total_seconds())
    resend_after_seconds: int = RESEND_COOLDOWN_SECONDS


def code_hash(otp_id: object, code: str) -> str:
    return hmac_hex(f"{otp_id}{code}")


def _generate_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def _lock(key: str) -> None:
    """Transaction-scoped advisory lock (safe on the Supabase transaction pooler)."""
    with connection.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [key])


def start_otp(raw_email: str, ip: str) -> OtpStarted:
    email = normalize_email(raw_email)
    ensure_allowed(email)
    email_h, ip_h = hash_email(email), hmac_hex(f"ip:{ip}")
    now = timezone.now()
    hour_ago = now - timedelta(hours=1)

    with transaction.atomic():
        _lock(f"otp-start:{email_h}")
        recent = EmailOTP.objects.filter(email_hash=email_h, created_at__gt=hour_ago)
        latest = recent.order_by("-created_at").first()
        if latest is not None:
            wait = RESEND_COOLDOWN_SECONDS - int((now - latest.created_at).total_seconds())
            if wait > 0:
                raise OtpCooldown(retry_after_seconds=wait)
        if recent.count() >= MAX_STARTS_PER_EMAIL_PER_HOUR:
            oldest = recent.order_by("created_at").first()
            assert oldest is not None  # noqa: S101 - count() >= 5 guarantees a row
            wait = int((oldest.created_at + timedelta(hours=1) - now).total_seconds())
            raise RateLimited(retry_after_seconds=max(wait, 1))
        ip_recent = EmailOTP.objects.filter(ip_hash=ip_h, created_at__gt=hour_ago)
        if ip_recent.count() >= MAX_STARTS_PER_IP_PER_HOUR:
            oldest_ip = ip_recent.order_by("created_at").first()
            assert oldest_ip is not None  # noqa: S101
            wait = int((oldest_ip.created_at + timedelta(hours=1) - now).total_seconds())
            raise RateLimited(retry_after_seconds=max(wait, 1))

        EmailOTP.objects.filter(
            email_hash=email_h, consumed_at__isnull=True, invalidated_at__isnull=True
        ).update(invalidated_at=now)

        code = _generate_code()
        otp = EmailOTP(email_hash=email_h, ip_hash=ip_h, expires_at=now + OTP_TTL)
        otp.code_hash = code_hash(otp.id, code)
        otp.save()

    # The row is committed and the advisory lock released before SMTP, so a slow mail server
    # never holds a DB connection or serialises other starts for this email.
    try:
        send_mail(
            subject="Your Campus Drop sign-in code",
            message=(
                f"Your Campus Drop code is {code}. It expires in 10 minutes.\n\n"
                "If you did not ask for it, ignore this email. If it landed in Junk or "
                "Quarantine, mark it as not junk."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )
    except Exception as exc:
        # The code never reached the user: delete it so it cannot be guessed and the failed
        # send does not count against the hourly quotas. Codes this start invalidated stay
        # invalidated; the user simply asks for a new one.
        logger.error("otp_email_failed", error_class=type(exc).__name__)
        EmailOTP.objects.filter(pk=otp.pk).delete()
        raise EmailUnavailable() from exc
    return OtpStarted()


def verify_otp(raw_email: str, code: str) -> tuple[User, bool]:
    """Check the latest live code. Returns (user, created). Raises domain errors otherwise."""
    email = normalize_email(raw_email)
    ensure_allowed(email)
    email_h = hash_email(email)
    now = timezone.now()
    outcome = "invalid"

    with transaction.atomic():
        otp = (
            EmailOTP.objects.select_for_update()
            .filter(
                email_hash=email_h,
                consumed_at__isnull=True,
                invalidated_at__isnull=True,
                expires_at__gt=now,
            )
            .order_by("-created_at")
            .first()
        )
        if otp is None:
            pass
        elif otp.attempts >= OTP_MAX_ATTEMPTS:
            outcome = "exceeded"
        elif constant_time_equal(otp.code_hash, code_hash(otp.id, code)):
            existing = User.objects.filter(email=email).first()
            if existing is not None and not existing.is_active:
                outcome = "disabled"
            else:
                otp.consumed_at = now
                otp.save(update_fields=["consumed_at"])
                user, created = _get_or_create_user(email, existing)
                audit.record("auth.login", status=AuditStatus.OK, user=user)
                return user, created
        else:
            otp.attempts += 1
            otp.save(update_fields=["attempts"])
            outcome = "exceeded" if otp.attempts >= OTP_MAX_ATTEMPTS else "invalid"

    if outcome == "exceeded":
        raise OtpAttemptsExceeded()
    if outcome == "disabled":
        raise AccountDisabled()
    raise OtpInvalid()


def _get_or_create_user(email: str, existing: User | None) -> tuple[User, bool]:
    if existing is not None:
        return existing, False
    user = User.objects.create_user(email)
    version = settings.CONSENT_VERSION
    Consent.objects.create(
        user=user, purpose=ConsentPurpose.ESSENTIAL, granted=True, version=version
    )
    Consent.objects.create(
        user=user, purpose=ConsentPurpose.ANALYTICS, granted=False, version=version
    )
    return user, True
