"""Read-only admin for support: plan metadata only (no item names, explanation or messages)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import admin

from copilot.models import CopilotPlan

if TYPE_CHECKING:
    from django.http import HttpRequest


@admin.register(CopilotPlan)
class CopilotPlanAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("id", "week_start", "status", "mode", "budget_paise", "total_paise")
    list_filter = ("status", "mode")
    fields = ("id", "week_start", "status", "mode", "budget_paise", "total_paise", "expires_at")
    readonly_fields = fields

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
