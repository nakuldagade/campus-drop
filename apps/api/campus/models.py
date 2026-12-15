"""Campus data: campuses, gates, pickup points, sections and break slots (M0)."""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class Campus(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=120)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "campuses"

    def __str__(self) -> str:
        return self.code


class Gate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="gates")
    number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campus", "number"], name="campus_gate_number_uniq"),
            models.CheckConstraint(condition=Q(number__gte=1), name="campus_gate_number_gte_1"),
        ]

    def __str__(self) -> str:
        return f"{self.campus.code} gate {self.number}"


class PickupPoint(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="pickup_points")
    gate = models.ForeignKey(Gate, on_delete=models.PROTECT, related_name="pickup_points")
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campus", "name"], name="campus_pickup_name_uniq"),
        ]

    def clean(self) -> None:
        if self.gate_id and self.campus_id and self.gate.campus_id != self.campus_id:
            raise ValidationError({"gate": "The gate must belong to the same campus."})

    def __str__(self) -> str:
        return self.name


class Section(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="sections")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=80)
    is_demo = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campus", "code"], name="campus_section_code_uniq"),
        ]
        indexes = [models.Index(fields=["campus", "is_active"], name="campus_section_active_idx")]

    def __str__(self) -> str:
        return f"{self.campus.code}/{self.code}"


class BreakSlot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="break_slots")
    weekday = models.PositiveSmallIntegerField(help_text="0 = Monday")
    start_time = models.TimeField(help_text="Campus timezone")
    end_time = models.TimeField(help_text="Campus timezone")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6), name="campus_break_weekday_0_6"
            ),
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")), name="campus_break_end_after_start"
            ),
            models.UniqueConstraint(
                fields=["section", "weekday", "start_time"], name="campus_break_slot_uniq"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.section} day {self.weekday} {self.start_time:%H:%M}"
