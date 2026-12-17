"""Enable RLS with no policies on the M3 tables (ADR 0003)."""

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

TABLES = (
    "fest_festevent",
    "fest_festscheduleitem",
    "fest_festpass",
    "fest_foodcourtvendor",
    "fest_foodcourtitem",
    "fest_festpickupslot",
    "fest_festpreorder",
    "fest_festpreorderline",
    "fest_dineoutbooking",
    "fest_scenesorder",
)


def _set(verb: str, schema_editor: BaseDatabaseSchemaEditor) -> None:
    if schema_editor.connection.vendor != "postgresql":
        return
    for table in TABLES:
        schema_editor.execute(
            f"ALTER TABLE {schema_editor.quote_name(table)} {verb} ROW LEVEL SECURITY"
        )


class Migration(migrations.Migration):
    dependencies = [("fest", "0001_initial")]

    operations = [
        migrations.RunPython(
            lambda apps, editor: _set("ENABLE", editor),
            lambda apps, editor: _set("DISABLE", editor),
        )
    ]
