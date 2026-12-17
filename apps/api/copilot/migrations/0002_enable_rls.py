"""Enable RLS with no policies on the copilot tables (ADR 0003). core.rls.enable_all is idempotent
and covers every table in the schema. Reversing is a no-op: it must not disable RLS on other
apps' tables."""

from django.db import migrations

from core.rls import enable_all


class Migration(migrations.Migration):
    dependencies = [("copilot", "0001_initial")]

    operations = [migrations.RunPython(enable_all, migrations.RunPython.noop)]
