import pytest
from django.core.management import call_command
from django.db import connection

from core.rls import disable_all

pytestmark = pytest.mark.django_db


def _unprotected() -> list[str]:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relkind = 'r' AND NOT c.relrowsecurity"
        )
        return sorted(r[0] for r in cur.fetchall())


def test_enable_rls_command_is_idempotent_and_restores_protection(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with connection.schema_editor() as editor:
        disable_all(None, editor)
    assert _unprotected()
    call_command("enable_rls")
    assert _unprotected() == []
    call_command("enable_rls")  # second run changes nothing and does not fail
    assert _unprotected() == []
    assert "RLS enabled" in capsys.readouterr().out
