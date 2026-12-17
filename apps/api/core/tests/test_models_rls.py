from datetime import timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent, Consent, EmailOTP, Role, User
from core.rls import disable_all, enable_all

pytestmark = pytest.mark.django_db


def test_email_unique_case_insensitive_and_lowercased_check() -> None:
    User.objects.create_user("A@x.co")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="a@X.co")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="MiXed@x.co")


def test_create_user_lowercases_and_is_unusable(user: User) -> None:
    u = User.objects.create_user("  Foo@Bar.co ")
    assert u.email == "foo@bar.co" and not u.has_usable_password()
    assert User.objects.get_by_natural_key("FOO@bar.co") == u


def test_diet_check_constraint() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("d@x.co", diet_preferences=["keto"])
    assert User.objects.create_user("e@x.co", diet_preferences=["veg", "high_protein"])


def test_essential_consent_cannot_be_ungranted(user: User) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        Consent.objects.create(user=user, purpose="essential", granted=False, version="v")


def test_role_unique_and_valid(user: User) -> None:
    Role.objects.create(user=user, role="marshal")
    with pytest.raises(IntegrityError), transaction.atomic():
        Role.objects.create(user=user, role="marshal")
    with pytest.raises(IntegrityError), transaction.atomic():
        Role.objects.create(user=user, role="root")


def test_otp_attempts_and_expiry_checks() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        EmailOTP.objects.create(
            email_hash="e",
            code_hash="c",
            ip_hash="i",
            attempts=6,
            expires_at=timezone.now() + timedelta(minutes=1),
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        EmailOTP.objects.create(
            email_hash="e",
            code_hash="c",
            ip_hash="i",
            expires_at=timezone.now() - timedelta(minutes=1),
        )


def test_audit_status_check() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditEvent.objects.create(
            correlation_id="6f1c2f58-6b7e-4a58-9d0e-0a5f4c6e7b11", event="x", status="maybe"
        )


def _rls_flags() -> dict[str, bool]:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT relname, relrowsecurity FROM pg_class c JOIN pg_namespace n "
            "ON n.oid = c.relnamespace WHERE n.nspname = current_schema() AND c.relkind = 'r'"
        )
        return dict(cur.fetchall())


def test_rls_is_enabled_on_ours_and_djangos_tables_and_is_reversible() -> None:
    flags = _rls_flags()
    # Every table in the schema, including django_migrations, must have RLS on.
    assert flags and all(flags.values()), [t for t, on in flags.items() if not on]
    for table in (
        "core_user",
        "core_consent",
        "campus_section",
        "django_session",
        "auth_group",
        "django_cache",
        "django_migrations",
        "core_auditevent",
        "core_usersession",
    ):
        assert flags[table] is True, table
    with connection.schema_editor() as editor:
        disable_all(None, editor)
    assert not any(_rls_flags().values())
    with connection.schema_editor() as editor:
        enable_all(None, editor)
    assert all(_rls_flags().values())
