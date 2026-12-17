from __future__ import annotations

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from core.models import AuditEvent, Consent, EmailOTP, IdempotencyRecord, Role, User


class RoleInline(admin.TabularInline):  # type: ignore[type-arg]
    model = Role
    fk_name = "user"
    extra = 0


@admin.register(User)
class UserAdmin(DjangoUserAdmin):  # type: ignore[type-arg]
    ordering = ("email",)
    list_display = ("email", "display_name", "section", "is_active", "is_staff", "created_at")
    list_filter = ("is_active", "is_staff", "section__campus")
    search_fields = ("email", "display_name")
    inlines = [RoleInline]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("display_name", "section", "diet_preferences")}),
        ("Access", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Dates", {"fields": ("last_login",)}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "password1", "password2")}),)
    readonly_fields = ("last_login",)


@admin.register(Consent)
class ConsentAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("user", "purpose", "granted", "version", "created_at")
    list_filter = ("purpose", "granted")

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False  # append-only


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("created_at", "event", "server", "tool", "status", "duration_ms")
    list_filter = ("event", "status", "server")

    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("created_at", "attempts", "expires_at", "consumed_at", "invalidated_at")
    exclude = ("email_hash", "code_hash", "ip_hash")

    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False


@admin.register(IdempotencyRecord)
class IdempotencyRecordAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("created_at", "user", "method", "path", "status")

    def has_add_permission(self, request: object) -> bool:
        return False

    def has_change_permission(self, request: object, obj: object = None) -> bool:
        return False
