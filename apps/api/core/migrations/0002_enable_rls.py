"""Enable RLS with no policies on every table that exists at this point (ADR 0003).

Tables created by later migrations (for example swiggy) are covered by running
`manage.py enable_rls`, or by their own migration calling core.rls.enable_all.
"""

from django.db import migrations

from core.rls import disable_all, enable_all


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
        ("campus", "0001_initial"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("sessions", "0001_initial"),
    ]

    operations = [migrations.RunPython(enable_all, disable_all)]
