from __future__ import annotations

from django.contrib import admin

from campus.models import BreakSlot, Campus, Gate, PickupPoint, Section


class GateInline(admin.TabularInline):  # type: ignore[type-arg]
    model = Gate
    extra = 0


@admin.register(Campus)
class CampusAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("code", "name", "timezone", "is_demo")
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
