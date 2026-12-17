"""Core models: user, roles, consent, email OTP, idempotency, audit (ADR 0002, 0003)."""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone


class DietPreference(models.TextChoices):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NON_VEG = "non_veg"
    HIGH_PROTEIN = "high_protein"


BASE_DIETS = frozenset({"veg", "jain", "eggetarian", "non_veg"})


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra: Any) -> User:
        if not email:
            raise ValueError("Email is required.")
        user = self.model(email=email.strip().lower(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra: Any) -> User:
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)

    def get_by_natural_key(self, username: str | None) -> User:
        return self.get(email=(username or "").strip().lower())


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254)
    display_name = models.CharField(max_length=60, blank=True)
    section = models.ForeignKey(
        "campus.Section", null=True, blank=True, on_delete=models.SET_NULL, related_name="users"
    )
    diet_preferences = ArrayField(
        models.CharField(max_length=16, choices=DietPreference.choices), default=list, blank=True
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="core_user_email_ci_uniq"),
            models.CheckConstraint(condition=Q(email=Lower("email")), name="core_user_email_lower"),
            models.CheckConstraint(
                condition=Q(diet_preferences__contained_by=list(DietPreference.values)),
                name="core_user_diet_valid",
            ),
        ]

    def __str__(self) -> str:
        return str(self.id)


class RoleName(models.TextChoices):
    MARSHAL = "marshal"
    ADMIN = "admin"
    VOLUNTEER = "volunteer"


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="roles")
    role = models.CharField(max_length=16, choices=RoleName.choices)
    granted_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "role"], name="core_role_user_role_uniq"),
            models.CheckConstraint(condition=Q(role__in=RoleName.values), name="core_role_valid"),
        ]


class ConsentPurpose(models.TextChoices):
    ESSENTIAL = "essential"
    ANALYTICS = "analytics"


class Consent(models.Model):
    """Append-only: the latest row per (user, purpose) is the current state."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consents")
    purpose = models.CharField(max_length=16, choices=ConsentPurpose.choices)
    granted = models.BooleanField()
    version = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(purpose__in=ConsentPurpose.values), name="core_consent_purpose_valid"
            ),
            models.CheckConstraint(
                condition=~Q(purpose="essential") | Q(granted=True),
                name="core_consent_essential_granted",
            ),
        ]
        indexes = [
            models.Index(
                F("user"), F("purpose"), F("created_at").desc(), name="core_consent_latest_idx"
            )
        ]


class EmailOTP(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email_hash = models.CharField(max_length=64)
    code_hash = models.CharField(max_length=64)
    ip_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(attempts__gte=0, attempts__lte=5), name="core_otp_attempts_0_5"
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F("created_at")), name="core_otp_expires_after_created"
            ),
        ]
        indexes = [
            models.Index(F("email_hash"), F("created_at").desc(), name="core_otp_email_idx"),
            models.Index(fields=["ip_hash", "created_at"], name="core_otp_ip_idx"),
            models.Index(fields=["created_at"], name="core_otp_created_idx"),
        ]


class IdempotencyStatus(models.TextChoices):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class IdempotencyRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="idempotency_records")
    key = models.CharField(max_length=128)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=255)
    request_hash = models.CharField(max_length=64)
    status = models.CharField(
        max_length=16, choices=IdempotencyStatus.choices, default=IdempotencyStatus.IN_PROGRESS
    )
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="core_idem_user_key_uniq"),
            models.CheckConstraint(
                condition=Q(status__in=IdempotencyStatus.values), name="core_idem_status_valid"
            ),
            models.CheckConstraint(
                condition=~Q(status="completed") | Q(response_status__isnull=False),
                name="core_idem_completed_has_response",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"], name="core_idem_status_idx"),
            models.Index(fields=["expires_at"], name="core_idem_expires_idx"),
        ]


class AuditStatus(models.TextChoices):
    OK = "ok"
    ERROR = "error"


class AuditEvent(models.Model):
    """Payload-free audit trail. No FK to User: rows are deleted by hashed_user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    correlation_id = models.UUIDField()
    event = models.CharField(max_length=64)
    server = models.CharField(max_length=16, blank=True)
    tool = models.CharField(max_length=64, blank=True)
    hashed_user = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=8, choices=AuditStatus.choices)
    error_class = models.CharField(max_length=64, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=AuditStatus.values), name="core_audit_status_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"], name="core_audit_status_idx"),
            models.Index(fields=["hashed_user", "created_at"], name="core_audit_user_idx"),
            models.Index(fields=["correlation_id"], name="core_audit_corr_idx"),
            models.Index(fields=["created_at"], name="core_audit_created_idx"),
        ]


class UserSession(models.Model):
    """Which Django session keys belong to which user, so DELETE /me can purge them by index
    instead of decoding every row of django_session. Written by the user_logged_in signal."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="session_keys")
    session_key = models.CharField(max_length=40, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user"], name="core_usersession_user_idx"),
            models.Index(fields=["created_at"], name="core_usersession_created_idx"),
        ]


class CacheEntry(models.Model):
    """Backing table for Django's DatabaseCache (rate limits, ADR 0002). Managed here so that it
    is created by migrate (and gets RLS) instead of by a separate createcachetable step."""

    cache_key = models.CharField(max_length=255, primary_key=True)
    value = models.TextField()
    expires = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "django_cache"


class ConfirmationPurpose(models.TextChoices):
    FOOD_PLACE = "food_place"
    DINEOUT_BOOK = "dineout_book"
    SCENES_ORDER = "scenes_order"


class ConfirmationToken(models.Model):
    """Single-use confirmation token state (ADR 0011). The token string itself is never stored,
    only its binding hash. `id` is the token's jti."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="confirmation_tokens")
    purpose = models.CharField(max_length=16, choices=ConfirmationPurpose.choices)
    subject_id = models.UUIDField()
    binding_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(purpose__in=ConfirmationPurpose.values),
                name="core_conftoken_purpose_valid",
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F("created_at")), name="core_conftoken_expiry_after"
            ),
            models.CheckConstraint(
                condition=Q(consumed_at__isnull=True) | Q(superseded_at__isnull=True),
                name="core_conftoken_one_end_state",
            ),
        ]
        indexes = [
            models.Index(
                fields=["purpose", "subject_id", "created_at"], name="core_conftoken_subject_idx"
            ),
            models.Index(fields=["expires_at"], name="core_conftoken_expires_idx"),
        ]
