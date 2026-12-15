"""Enable RLS with no policies on the swiggy tables (ADR 0003) via core.rls.enable_all."""

from typing import Any

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

from core.rls import enable_all

TABLES = ("swiggy_swiggyoauthclient", "swiggy_swiggyconnection", "swiggy_oauthstate")


def disable_swiggy(apps: Any, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Reverse only our own tables; core.rls.disable_all would also unprotect core's tables."""
    if schema_editor.connection.vendor != "postgresql":
        return
    for table in TABLES:
        schema_editor.execute(
            f"ALTER TABLE {schema_editor.quote_name(table)} DISABLE ROW LEVEL SECURITY"
        )


class Migration(migrations.Migration):
    dependencies = [("swiggy", "0001_initial"), ("core", "0002_enable_rls")]

    operations = [migrations.RunPython(enable_all, disable_swiggy)]
