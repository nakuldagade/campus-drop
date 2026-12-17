"""Fest Mode data model (docs/api-contract-m3.md section 4, ADRs 0020-0022)."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import F, Q


class FestEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    campus = models.ForeignKey("campus.Campus", on_delete=models.CASCADE, related_name="+")
    starts_on = models.DateField()
    ends_on = models.DateField()
    venue = models.CharField(max_length=200)
    registration_opens_at = models.DateTimeField()
    registration_closes_at = models.DateTimeField()
    pass_capacity = models.PositiveIntegerField()
    passes_issued = models.PositiveIntegerField(default=0, editable=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_on__gte=F("starts_on")), name="fest_event_dates"
            ),
            models.CheckConstraint(
                condition=Q(passes_issued__lte=F("pass_capacity")), name="fest_event_capacity"
            ),
            models.CheckConstraint(
                condition=Q(registration_closes_at__gt=F("registration_opens_at")),
                name="fest_event_window",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class FestScheduleItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(FestEvent, on_delete=models.CASCADE, related_name="schedule")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    title = models.CharField(max_length=120)
    location = models.CharField(max_length=120)
    sort_order = models.SmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="fest_schedule_end_after_start"
            )
        ]
        indexes = [models.Index(fields=["event", "starts_at"], name="fest_schedule_idx")]

    def __str__(self) -> str:
        return self.title


class FestPass(models.Model):
    """The signed token is not stored: Ed25519 is deterministic (ADR 0020)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(FestEvent, on_delete=models.CASCADE, related_name="passes")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="fest_passes")
    short_code = models.CharField(max_length=8)
    kid = models.CharField(max_length=16)
    issued_at = models.DateTimeField()
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    check_in_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "fest passes"
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="fest_pass_event_user_uniq"),
            models.UniqueConstraint(fields=["event", "short_code"], name="fest_pass_code_uniq"),
            models.CheckConstraint(
                condition=Q(valid_until__gt=F("valid_from")), name="fest_pass_validity"
            ),
        ]
        indexes = [models.Index(fields=["event", "checked_in_at"], name="fest_pass_checkin_idx")]


class FoodCourtVendor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(FestEvent, on_delete=models.CASCADE, related_name="vendors")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    pickup_point = models.ForeignKey(
        "campus.PickupPoint", on_delete=models.PROTECT, related_name="+"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "name"], name="fest_vendor_name_uniq")
        ]

    def __str__(self) -> str:
        return self.name


class FoodCourtItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(FoodCourtVendor, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=120)
    price_paise = models.PositiveIntegerField()
    is_veg = models.BooleanField(default=True)
    is_available = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendor", "name"], name="fest_item_name_uniq"),
            models.CheckConstraint(
                condition=Q(price_paise__gte=100, price_paise__lte=100000),
                name="fest_item_price_range",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class FestPickupSlot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(FestEvent, on_delete=models.CASCADE, related_name="slots")
    pickup_point = models.ForeignKey(
        "campus.PickupPoint", on_delete=models.PROTECT, related_name="+"
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField()
    booked = models.PositiveSmallIntegerField(default=0, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="fest_slot_end_after_start"
            ),
            models.CheckConstraint(
                condition=Q(booked__lte=F("capacity")), name="fest_slot_capacity"
            ),
        ]
        indexes = [models.Index(fields=["event", "starts_at"], name="fest_slot_idx")]

    def __str__(self) -> str:
        return f"{self.starts_at:%d %b %H:%M} UTC"


class PreorderStatus(models.TextChoices):
    PLACED = "placed"
    COLLECTED = "collected"
    CANCELLED = "cancelled"


class FestPreorder(models.Model):
    """Our own order, not a Swiggy order (ADR 0021)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="fest_preorders")
    vendor = models.ForeignKey(FoodCourtVendor, on_delete=models.PROTECT, related_name="+")
    slot = models.ForeignKey(FestPickupSlot, on_delete=models.PROTECT, related_name="preorders")
    status = models.CharField(
        max_length=12, choices=PreorderStatus.choices, default=PreorderStatus.PLACED
    )
    total_paise = models.PositiveIntegerField()
    pickup_code_hash = models.CharField(max_length=64)
    pickup_code_ct = models.BinaryField()
    collected_at = models.DateTimeField(null=True, blank=True)
    collected_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(total_paise__lte=100000), name="fest_preorder_total_cap"
            ),
            models.CheckConstraint(
                condition=Q(status__in=PreorderStatus.values), name="fest_preorder_status"
            ),
            models.UniqueConstraint(
                fields=["slot", "pickup_code_hash"],
                condition=Q(status="placed"),
                name="fest_preorder_code_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "status"], name="fest_preorder_user_idx"),
            models.Index(fields=["slot", "status"], name="fest_preorder_slot_idx"),
            models.Index(fields=["status", "created_at"], name="fest_preorder_status_idx"),
        ]


class FestPreorderLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preorder = models.ForeignKey(FestPreorder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(FoodCourtItem, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    unit_price_paise = models.PositiveIntegerField()
    quantity = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["preorder", "item"], name="fest_line_item_uniq"),
            models.CheckConstraint(
                condition=Q(quantity__gte=1, quantity__lte=10), name="fest_line_quantity"
            ),
        ]


class DineoutStatus(models.TextChoices):
    DRAFT = "draft"
    PLACING = "placing"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class DineoutBooking(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="dineout_bookings")
    restaurant_id = models.CharField(max_length=64)
    restaurant_name = models.CharField(max_length=200)
    slot_id = models.CharField(max_length=64)
    item_id = models.CharField(max_length=96)
    reservation_time = models.BigIntegerField()
    display_time = models.CharField(max_length=32)
    booking_date = models.DateField()
    guest_count = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=12, choices=DineoutStatus.choices, default=DineoutStatus.DRAFT
    )
    swiggy_order_id = models.CharField(max_length=64, blank=True)
    send_count = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(guest_count__gte=1, guest_count__lte=20), name="fest_dineout_guests"
            ),
            models.CheckConstraint(condition=Q(send_count__lte=1), name="fest_dineout_one_send"),
            models.CheckConstraint(
                condition=Q(status__in=DineoutStatus.values), name="fest_dineout_status"
            ),
            models.UniqueConstraint(
                fields=["swiggy_order_id"],
                condition=~Q(swiggy_order_id=""),
                name="fest_dineout_order_uniq",
            ),
            models.UniqueConstraint(
                fields=["user", "restaurant_id", "reservation_time"],
                condition=Q(status__in=["placing", "confirmed"]),
                name="fest_dineout_active_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"], name="fest_dineout_user_idx"),
            models.Index(fields=["expires_at"], name="fest_dineout_expiry_idx"),
        ]


class ScenesStatus(models.TextChoices):
    DRAFT = "draft"
    PLACING = "placing"
    PENDING_PAYMENT = "pending_payment"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REFUND_INITIATED = "refund_initiated"
    UNKNOWN = "unknown"


class ScenesOrder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="scenes_orders")
    event_id = models.CharField(max_length=64)
    event_title = models.CharField(max_length=200)
    venue_id = models.CharField(max_length=64)
    show_id = models.CharField(max_length=64)
    ticket_id = models.CharField(max_length=64)
    ticket_name = models.CharField(max_length=120, blank=True)
    show_time = models.CharField(max_length=32)  # verbatim show_time_unix
    show_time_ist = models.CharField(max_length=40)
    guest_count = models.PositiveSmallIntegerField()
    cart_key = models.CharField(max_length=256, blank=True)  # wiped at terminal states
    checkout_mode = models.CharField(max_length=12)
    amount_paise = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20, choices=ScenesStatus.choices, default=ScenesStatus.DRAFT
    )
    send_count = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    swiggy_order_id = models.CharField(max_length=64, blank=True)
    paas_id = models.CharField(max_length=64, blank=True)
    payment_state = models.CharField(max_length=20, blank=True)
    payment_deadline_at = models.DateTimeField(null=True, blank=True)
    last_payment_check_at = models.DateTimeField(null=True, blank=True)
    bridge_url = models.TextField(blank=True)
    upi_qr_value = models.TextField(blank=True)  # wiped at terminal states
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(guest_count__gte=1, guest_count__lte=20), name="fest_scenes_guests"
            ),
            models.CheckConstraint(condition=Q(send_count__lte=1), name="fest_scenes_one_send"),
            models.CheckConstraint(
                condition=~Q(checkout_mode="UNAVAILABLE") | Q(status__in=["draft", "cancelled"]),
                name="fest_scenes_unavailable_never_sent",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ScenesStatus.values), name="fest_scenes_status"
            ),
            models.UniqueConstraint(
                fields=["swiggy_order_id"],
                condition=~Q(swiggy_order_id=""),
                name="fest_scenes_order_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"], name="fest_scenes_user_idx"),
            models.Index(
                fields=["payment_state", "payment_deadline_at"], name="fest_scenes_payment_idx"
            ),
            models.Index(fields=["expires_at"], name="fest_scenes_expiry_idx"),
        ]
