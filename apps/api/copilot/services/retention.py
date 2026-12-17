"""Copilot retention and data-export hooks (DPDP; contract M2 section 5).

INTEGRATION POINT (core owner): call `purge_expired()` from
`core/management/commands/purge_expired.py` and merge `export_for(user)` into
`core/services/account.py::export_user` under the key "copilot". DELETE /me already cascades.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.utils import timezone

from copilot.models import CopilotMessage, CopilotPlan

if TYPE_CHECKING:
    from datetime import datetime

    from core.models import User


def purge_expired(now: datetime | None = None) -> dict[str, int]:
    """Messages after 7 days; plans (and their items) at expires_at."""
    at = now or timezone.now()
    return {
        "copilot_message": CopilotMessage.objects.filter(expires_at__lt=at).delete()[0],
        "copilot_plan": CopilotPlan.objects.filter(expires_at__lt=at).delete()[0],
    }


def export_for(user: User, now: datetime | None = None) -> dict[str, Any]:
    at = now or timezone.now()
    plans = [
        {
            "week_start": p.week_start,
            "status": p.status,
            "budget_paise": p.budget_paise,
            "total_paise": p.total_paise,
            "created_at": p.created_at,
            "items": [
                {
                    "day": i.day,
                    "slot": i.slot,
                    "name": i.name,
                    "restaurant": i.restaurant_name,
                    "price_paise": i.price_paise,
                }
                for i in p.items.all().order_by("day", "slot")
            ],
        }
        for p in CopilotPlan.objects.filter(user=user).order_by("created_at")
    ]
    messages = [
        {"role": m.role, "content": m.content, "created_at": m.created_at}
        for m in CopilotMessage.objects.filter(user=user, expires_at__gte=at).order_by("created_at")
    ]
    return {"plans": plans, "messages": messages}
