"""Copilot data is part of the DPDP export and the daily purge."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from copilot.models import CopilotMessage
from core.models import User
from core.services import account, copilot_bridge


@pytest.mark.django_db
def test_copilot_data_is_exported_and_purged() -> None:
    user = User.objects.create(email="cp@example.edu")
    CopilotMessage.objects.create(
        user=user, role="user", content="veg lunch", expires_at=timezone.now() + timedelta(days=1)
    )

    exported = account.export_user(user)["copilot"]
    assert [m["content"] for m in exported["messages"]] == ["veg lunch"]

    counts = copilot_bridge.purge(timezone.now() + timedelta(days=2))
    assert counts["copilot_message"] == 1
    assert not CopilotMessage.objects.filter(user=user).exists()
