"""Swiggy OAuth client, per-user connection (encrypted tokens) and OAuth state (ADR 0004).

Ciphertext columns are written only by swiggy/vault.py. No table stores Swiggy responses.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class SwiggyOAuthClient(models.Model):
    """One dynamically registered client per (issuer, redirect_uri)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    issuer = models.URLField(max_length=255)
    redirect_uri = models.URLField(max_length=255)
    client_id = models.CharField(max_length=255)
    client_secret_ct = models.BinaryField(null=True, blank=True)
    registered_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["issuer", "redirect_uri"], name="swiggy_client_issuer_redirect_uniq"
            ),
        ]

    def __str__(self) -> str:
        return f"SwiggyOAuthClient({self.issuer})"


class ConnectionStatus(models.TextChoices):
    ACTIVE = "active"
    REVOKED = "revoked"


class RevokedReason(models.TextChoices):
    USER_DISCONNECT = "user_disconnect"
    ACCOUNT_DELETED = "account_deleted"
    INVALID_GRANT = "invalid_grant"
    SESSION_REVOKED = "session_revoked"
    DECRYPT_FAILED = "decrypt_failed"


class SwiggyConnection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="swiggy_connection"
    )
    oauth_client = models.ForeignKey(
        SwiggyOAuthClient, on_delete=models.PROTECT, related_name="connections"
    )
    status = models.CharField(
        max_length=16, choices=ConnectionStatus.choices, default=ConnectionStatus.ACTIVE
    )
    access_token_ct = models.BinaryField(null=True, blank=True)
    refresh_token_ct = models.BinaryField(null=True, blank=True)
    scope = models.CharField(max_length=255, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField()
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    swiggy_user_hash = models.CharField(max_length=64, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=32, choices=RevokedReason.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=ConnectionStatus.values),
                name="swiggy_conn_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(revoked_reason="") | Q(revoked_reason__in=RevokedReason.values),
                name="swiggy_conn_revoked_reason_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="active",
                        access_token_ct__isnull=False,
                        expires_at__isnull=False,
                        revoked_at__isnull=True,
                    )
                    | Q(
                        status="revoked",
                        access_token_ct__isnull=True,
                        refresh_token_ct__isnull=True,
                        revoked_at__isnull=False,
                    )
                ),
                name="swiggy_conn_tokens_match_status",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"], name="swiggy_conn_status_idx"),
            models.Index(fields=["status", "expires_at"], name="swiggy_conn_expiry_idx"),
        ]

    def __str__(self) -> str:
        return f"SwiggyConnection({self.status})"

    @property
    def is_active(self) -> bool:
        return self.status == ConnectionStatus.ACTIVE


class OAuthState(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="swiggy_oauth_states"
    )
    oauth_client = models.ForeignKey(
        SwiggyOAuthClient, on_delete=models.CASCADE, related_name="states"
    )
    state_hash = models.CharField(max_length=64)
    code_verifier_ct = models.BinaryField()
    redirect_uri = models.URLField(max_length=255)
    return_to = models.CharField(max_length=201, default="/profile")
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["state_hash"], name="swiggy_state_hash_uniq"),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F("created_at")), name="swiggy_state_expiry_after"
            ),
        ]
        indexes = [
            models.Index(F("user"), F("created_at").desc(), name="swiggy_state_user_idx"),
            models.Index(fields=["expires_at"], name="swiggy_state_expires_idx"),
        ]

    def __str__(self) -> str:
        return "OAuthState"
