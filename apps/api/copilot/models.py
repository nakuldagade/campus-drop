"""Copilot data (contract M2 section 5). Plans hold only the Swiggy-derived item names and prices
the user's weekly plan needs; they expire 14 days after week_start. Messages are minimised and
expire after 7 days. The DB enforces total ≤ budget."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q


class PlanStatus(models.TextChoices):
    ACTIVE = "active"
    ARCHIVED = "archived"


class PlanMode(models.TextChoices):
    AI = "ai"
    FALLBACK = "fallback"


class ExplanationSource(models.TextChoices):
    LLM = "llm"
    TEMPLATE = "template"


class PlanSlot(models.TextChoices):
    LUNCH = "lunch"
    DINNER = "dinner"


class SourceToolChoice(models.TextChoices):
    GET_RESTAURANT_MENU = "get_restaurant_menu"
    SEARCH_MENU = "search_menu"


class MessageRole(models.TextChoices):
    USER = "user"
    ASSISTANT = "assistant"


DIET_LABEL_VALUES = ["veg", "likely_jain", "protein_rich"]


class CopilotPlan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="copilot_plans"
    )
    week_start = models.DateField()
    status = models.CharField(max_length=8, choices=PlanStatus.choices, default=PlanStatus.ACTIVE)
    mode = models.CharField(max_length=8, choices=PlanMode.choices)
    budget_paise = models.PositiveIntegerField()
    total_paise = models.PositiveIntegerField()
    constraints = models.JSONField(default=dict)  # our validated constraint schema only
    lunch_address_id = models.CharField(max_length=64, blank=True)
    dinner_address_id = models.CharField(max_length=64, blank=True)
    explanation = models.TextField(max_length=1200)
    explanation_source = models.CharField(max_length=8, choices=ExplanationSource.choices)
    generated_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(total_paise__lte=F("budget_paise")), name="copilot_plan_within_budget"
            ),
            models.CheckConstraint(
                condition=Q(budget_paise__gte=10000, budget_paise__lte=2000000),
                name="copilot_plan_budget_range",
            ),
            models.CheckConstraint(
                condition=Q(week_start__iso_week_day=1), name="copilot_plan_week_start_monday"
            ),
            models.CheckConstraint(
                condition=Q(status__in=PlanStatus.values), name="copilot_plan_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(mode__in=PlanMode.values), name="copilot_plan_mode_valid"
            ),
            models.CheckConstraint(
                condition=Q(explanation_source__in=ExplanationSource.values),
                name="copilot_plan_source_valid",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(status="active"),
                name="copilot_plan_one_active_per_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="copilot_plan_user_idx"),
            models.Index(fields=["expires_at"], name="copilot_plan_expires_idx"),
            models.Index(fields=["status", "created_at"], name="copilot_plan_status_idx"),
        ]


class CopilotPlanItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(CopilotPlan, on_delete=models.CASCADE, related_name="items")
    day = models.PositiveSmallIntegerField()
    slot = models.CharField(max_length=8, choices=PlanSlot.choices)
    restaurant_id = models.CharField(max_length=64)
    restaurant_name = models.CharField(max_length=200)
    menu_item_id = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    price_paise = models.PositiveIntegerField()
    is_veg = models.BooleanField(null=True)
    diet_labels = ArrayField(models.CharField(max_length=16), default=list, blank=True)
    source_tool = models.CharField(max_length=24, choices=SourceToolChoice.choices)
    price_fetched_at = models.DateTimeField()
    # INTEGRATION POINT: the contract has `scheduled_room` FK drop.GroupRoom (SET_NULL). The drop
    # app is still being built, so the room is referenced by id and code until it is installed;
    # a later migration converts scheduled_room_id into the FK.
    scheduled_room_id = models.UUIDField(null=True, blank=True)
    scheduled_room_code = models.CharField(max_length=6, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "day", "slot"], name="copilot_item_plan_day_slot_uniq"
            ),
            models.CheckConstraint(
                condition=Q(day__gte=0, day__lte=6), name="copilot_item_day_0_6"
            ),
            models.CheckConstraint(
                condition=Q(price_paise__gte=1, price_paise__lte=100000),
                name="copilot_item_price_range",
            ),
            models.CheckConstraint(
                condition=~Q(slot="lunch") | Q(day__lte=4), name="copilot_item_lunch_weekday"
            ),
            models.CheckConstraint(
                condition=Q(slot__in=PlanSlot.values), name="copilot_item_slot_valid"
            ),
            models.CheckConstraint(
                condition=Q(diet_labels__contained_by=DIET_LABEL_VALUES),
                name="copilot_item_labels_valid",
            ),
        ]


class CopilotMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="copilot_messages"
    )
    plan = models.ForeignKey(
        CopilotPlan, null=True, blank=True, on_delete=models.SET_NULL, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=MessageRole.choices)
    content = models.TextField(max_length=600)
    intent = models.CharField(max_length=16, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=MessageRole.values), name="copilot_message_role_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"], name="copilot_msg_user_idx"),
            models.Index(fields=["expires_at"], name="copilot_msg_expires_idx"),
        ]
