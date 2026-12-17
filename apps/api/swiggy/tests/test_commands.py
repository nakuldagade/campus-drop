"""Management commands, the DELETE /me hook, and model constraints."""

from __future__ import annotations

from io import StringIO

import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone
from pytest_django.fixtures import Settings as SettingsWrapper

from core.models import User
from swiggy import services, vault
from swiggy.models import ConnectionStatus, OAuthState, RevokedReason, SwiggyConnection
from swiggy.tests.conftest import TEST_KEY, Fake, drive

pytestmark = pytest.mark.django_db


def test_rotate_fernet_moves_every_ciphertext_to_newest_key(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    before = SwiggyConnection.objects.get(user=connected_user)
    access = vault.decrypt(before.access_token_ct)  # type: ignore[arg-type]
    new_key = Fernet.generate_key().decode()
    settings.FERNET_KEYS = [new_key, TEST_KEY]
    out = StringIO()
    call_command("rotate_fernet", stdout=out)
    assert "Rotated" in out.getvalue()
    settings.FERNET_KEYS = [new_key]  # old key retired
    after = SwiggyConnection.objects.get(user=connected_user)
    assert vault.decrypt(after.access_token_ct) == access  # type: ignore[arg-type]
    assert vault.decrypt(OAuthState.objects.get().code_verifier_ct)


def test_rotate_fernet_fails_loudly_on_unknown_ciphertext(
    fake: Fake, connected_user: User, settings: SettingsWrapper
) -> None:
    settings.FERNET_KEYS = [Fernet.generate_key().decode()]
    with pytest.raises(CommandError):
        call_command("rotate_fernet", stdout=StringIO())


def test_register_client_command_is_idempotent(fake: Fake) -> None:
    out = StringIO()
    call_command("swiggy_register_client", stdout=out)
    call_command("swiggy_register_client", stdout=out)
    assert fake.count("register") == 1
    assert fake.base in out.getvalue()


def test_revoke_for_user_hook(fake: Fake, connected_user: User) -> None:
    drive(services.revoke_for_user(connected_user))
    conn = SwiggyConnection.objects.get(user=connected_user)
    assert conn.status == ConnectionStatus.REVOKED
    assert conn.revoked_reason == RevokedReason.ACCOUNT_DELETED
    assert fake.count("logout") == 1


def test_bridge_calls_revoke_hook_and_cascade(fake: Fake, connected_user: User) -> None:
    from asgiref.sync import async_to_sync

    from core.services import swiggy_bridge

    async_to_sync(swiggy_bridge.revoke_for_user)(connected_user)
    assert not swiggy_bridge.is_connected(connected_user)
    connected_user.delete()
    assert not SwiggyConnection.objects.exists()
    assert not OAuthState.objects.exists()


def test_check_constraint_forbids_tokens_on_revoked_rows(fake: Fake, connected_user: User) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        SwiggyConnection.objects.filter(user=connected_user).update(
            status=ConnectionStatus.REVOKED, revoked_at=timezone.now()
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        SwiggyConnection.objects.filter(user=connected_user).update(revoked_reason="bogus")
