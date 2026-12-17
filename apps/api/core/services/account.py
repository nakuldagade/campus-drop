"""Data export and account deletion (DPDP user rights)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from core.hashing import hash_email, hash_user_id
from core.models import AuditEvent, AuditStatus, Consent, EmailOTP, User, UserSession
from core.services import audit, copilot_bridge, drop_bridge, fest_bridge, swiggy_bridge
from core.services.profile import roles_for, section_summary

EXPORT_VERSION = "1"
AUDIT_WINDOW = timedelta(days=90)
SWIGGY_NOTE = "Data held by Swiggy is available from the Swiggy app."


def export_user(user: User) -> dict[str, Any]:
    user = User.objects.select_related("section__campus").get(pk=user.pk)
    now = timezone.now()
    consents = [
        {
            "purpose": c.purpose,
            "granted": c.granted,
            "version": c.version,
            "created_at": c.created_at,
        }
        for c in Consent.objects.filter(user=user).order_by("created_at", "purpose")
    ]
    events = [
        {
            "correlation_id": e.correlation_id,
            "event": e.event,
            "server": e.server or None,
            "tool": e.tool or None,
            "status": e.status,
            "duration_ms": e.duration_ms,
            "created_at": e.created_at,
        }
        for e in AuditEvent.objects.filter(
            hashed_user=hash_user_id(user.id), created_at__gte=now - AUDIT_WINDOW
        ).order_by("created_at")
    ]
    section = section_summary(user.section)
    return {
        "export_version": EXPORT_VERSION,
        "generated_at": now,
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name or None,
            "created_at": user.created_at,
            "last_login": user.last_login,
        },
        "profile": {"section": section, "diet_preferences": list(user.diet_preferences)},
        "roles": roles_for(user),
        "consents_history": consents,
        "swiggy_connection": swiggy_bridge.connection_summary(user),
        "audit_events": events,
        "drop": drop_bridge.export_for_user(user),
        "copilot": copilot_bridge.export_for_user(user),
        "fest": fest_bridge.export_for_user(user),
        "swiggy_data_note": SWIGGY_NOTE,
    }


def track_session(sender: Any, request: Any, user: Any, **kwargs: Any) -> None:  # noqa: ARG001
    """user_logged_in receiver: remember the (rotated) session key for this user."""
    key = getattr(getattr(request, "session", None), "session_key", None)
    if key and user is not None:
        UserSession.objects.update_or_create(session_key=key, defaults={"user": user})


def purge_sessions(user_id: str) -> int:
    """Delete every server-side session belonging to the user (indexed by UserSession)."""
    keys = list(UserSession.objects.filter(user_id=user_id).values_list("session_key", flat=True))
    deleted = Session.objects.filter(pk__in=keys).delete()[0]
    UserSession.objects.filter(user_id=user_id).delete()
    return deleted


def delete_account(user: User) -> None:
    """Hard-delete the user and all derived data. Call the Swiggy revoke hook before this."""
    user_id, hashed_user, email_hash = str(user.pk), hash_user_id(user.pk), hash_email(user.email)
    with transaction.atomic():
        purge_sessions(user_id)
        User.objects.filter(pk=user.pk).delete()  # cascades Role, Consent, Idempotency, Swiggy
        AuditEvent.objects.filter(hashed_user=hashed_user).delete()
        EmailOTP.objects.filter(email_hash=email_hash).delete()
        # Anonymous row: proves a deletion happened without linking it to the person.
        audit.record("account.delete", status=AuditStatus.OK)
