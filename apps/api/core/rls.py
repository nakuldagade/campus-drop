"""Row Level Security helpers (ADR 0003): RLS on, no policies, so anon/authenticated roles read
nothing. The Django role owns the tables and bypasses RLS."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def _tables(schema_editor: BaseDatabaseSchemaEditor) -> list[str]:
    with schema_editor.connection.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
        return sorted(row[0] for row in cur.fetchall())


def _apply(schema_editor: BaseDatabaseSchemaEditor, verb: str) -> None:
    if schema_editor.connection.vendor != "postgresql":
        return
    qn = schema_editor.quote_name
    for table in _tables(schema_editor):
        schema_editor.execute(f"ALTER TABLE {qn(table)} {verb} ROW LEVEL SECURITY")


def enable_all(apps: Any, schema_editor: BaseDatabaseSchemaEditor) -> None:
    _apply(schema_editor, "ENABLE")


def disable_all(apps: Any, schema_editor: BaseDatabaseSchemaEditor) -> None:
    _apply(schema_editor, "DISABLE")
