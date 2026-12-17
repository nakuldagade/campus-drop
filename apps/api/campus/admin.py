from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import admin, messages

from campus.models import BreakSlot, Campus, DropWindow, Gate, PickupPoint, Section
from campus.services.drops import MergeRefused, merge_windows

if TYPE_CHECKING:
    from django.http import HttpRequest


class GateInline(admin.TabularInline):  # type: ignore[type-arg]
    model = Gate
    extra = 0


@admin.register(Campus)
class CampusAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("code", "name", "timezone", "is_demo", "restaurant_radius_m")
    inlines = [GateInline]


@admin.register(Gate)
class GateAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("campus", "number", "name")
    list_filter = ("campus",)


@admin.register(PickupPoint)
class PickupPointAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "campus", "gate", "is_active")
    list_filter = ("campus", "is_active")


class BreakSlotInline(admin.TabularInline):  # type: ignore[type-arg]
    model = BreakSlot
    extra = 0


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("code", "name", "campus", "is_demo", "is_active")
    list_filter = ("campus", "is_demo", "is_active")
    search_fields = ("code", "name")
    inlines = [BreakSlotInline]


@admin.register(BreakSlot)
class BreakSlotAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("section", "weekday", "start_time", "end_time")
    list_filter = ("weekday", "section__campus")


@admin.register(DropWindow)
class DropWindowAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = (
        "campus",
        "date",
        "break_start",
        "delivery_target",
        "cutoff_at",
        "status",
        "merged_into",
    )
    list_filter = ("campus", "date", "status")
    actions = ["merge_selected"]

    @admin.action(description="Merge selected windows")
    def merge_selected(self, request: HttpRequest, queryset: Any) -> None:
        try:
            target = merge_windows(list(queryset))
        except MergeRefused as exc:
            self.message_user(request, f"Not merged: {exc}", level=messages.ERROR)
            return
        self.message_user(request, f"Merged into the {target.break_start:%H:%M} window.")
