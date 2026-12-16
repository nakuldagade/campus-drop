"""Enable RLS with no policies on the M1 tables (ADR 0003, contract section 5)."""

from typing import Any

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

from core.rls import enable_all

TABLES = (
    "campus_dropwindow",
    "campus_dropwindow_sections",
    "core_confirmationtoken",
    "drop_grouproom",
    "drop_roommember",
    "drop_cartline",
    "drop_order",
    "drop_splitentry",
    "drop_roomstatusevent",
)


def disable_m1(apps: Any, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Reverse only our own tables."""
    if schema_editor.connection.vendor != "postgresql":
        return
    for table in TABLES:
        schema_editor.execute(
            f"ALTER TABLE {schema_editor.quote_name(table)} DISABLE ROW LEVEL SECURITY"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("drop", "0001_initial"),
        ("core", "0004_confirmationtoken"),
        ("campus", "0002_drop_windows"),
        ("swiggy", "0002_enable_rls"),
    ]

    operations = [migrations.RunPython(enable_all, disable_m1)]
