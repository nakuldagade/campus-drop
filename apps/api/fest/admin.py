"""Django admin: event and schedule, vendors, slots; passes and bookings are read-only."""

from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.utils import timezone

from fest import models as m
from fest.errors import PreorderNotActive
from fest.services import preorders


class ReadOnlyAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False


class ScheduleInline(admin.TabularInline):  # type: ignore[type-arg]
    model = m.FestScheduleItem
    extra = 0


@admin.register(m.FestEvent)
class FestEventAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "starts_on", "ends_on", "passes_issued", "pass_capacity", "is_active")
    inlines = [ScheduleInline]


class ItemInline(admin.TabularInline):  # type: ignore[type-arg]
    model = m.FoodCourtItem
    extra = 0


@admin.register(m.FoodCourtVendor)
class VendorAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "event", "is_active")
    inlines = [ItemInline]


@admin.register(m.FestPickupSlot)
class SlotAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("event", "starts_at", "ends_at", "booked", "capacity")


@admin.register(m.FestPass)
class PassAdmin(ReadOnlyAdmin):
    list_display = ("event", "user", "issued_at", "checked_in_at", "revoked_at")
    actions = ["revoke"]

    @admin.action(description="Revoke selected passes")
    def revoke(self, request: Any, queryset: Any) -> None:
        queryset.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())


@admin.register(m.FestPreorder)
class PreorderAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "vendor", "slot", "status", "total_paise")
    exclude = ("pickup_code_hash", "pickup_code_ct")
    actions = ["cancel"]

    @admin.action(description="Cancel selected pre-orders")
    def cancel(self, request: Any, queryset: Any) -> None:
        for order in queryset:
            try:
                preorders.release(order.pk, by_user=None)
            except PreorderNotActive:
                continue


@admin.register(m.DineoutBooking)
class DineoutBookingAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "restaurant_name", "booking_date", "status")


@admin.register(m.ScenesOrder)
class ScenesOrderAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "event_title", "status", "amount_paise")
    exclude = ("cart_key", "upi_qr_value", "bridge_url")
