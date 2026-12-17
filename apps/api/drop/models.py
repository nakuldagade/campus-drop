"""Campus Drop group rooms, orders and split ledger (contract section 5, ADR 0010)."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class RoomStatus(models.TextChoices):
    DRAFT = "DRAFT"
    LOCKED = "LOCKED"
    SYNCED = "SYNCED"
    AWAITING_CONFIRM = "AWAITING_CONFIRM"
    PLACING = "PLACING"
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PLACED = "PLACED"
    TRACKING = "TRACKING"
    AT_POINT = "AT_POINT"
    HANDED_OVER = "HANDED_OVER"
    CART_CHANGED = "CART_CHANGED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class CancelReason(models.TextChoices):
    HOST = "host"
    ACCOUNT_DELETED = "account_deleted"
    ADMIN = "admin"
    SWIGGY_CANCELLED = "swiggy_cancelled"


class PaymentMethod(models.TextChoices):
    COD = "COD"
    UPI = "UPI"


class GroupRoom(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    drop = models.ForeignKey("campus.DropWindow", on_delete=models.PROTECT, related_name="rooms")
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="hosted_rooms",
    )
    restaurant_id = models.CharField(max_length=64)
    restaurant_name = models.CharField(max_length=200)
    address_id = models.CharField(max_length=64)
    invite_code = models.CharField(max_length=6)
    status = models.CharField(max_length=20, choices=RoomStatus.choices, default=RoomStatus.DRAFT)
    version = models.PositiveIntegerField(default=1)
    split_from = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="splits"
    )
    cart_replace_ack_at = models.DateTimeField()
    locked_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(null=True, blank=True)
    synced_snapshot = models.JSONField(null=True, blank=True)
    synced_items_hash = models.CharField(max_length=64, blank=True)
    synced_to_pay_paise = models.PositiveIntegerField(null=True, blank=True)
    payment_method = models.CharField(max_length=3, blank=True)
    coupon_code = models.CharField(max_length=64, blank=True)
    host_vpa_ct = models.BinaryField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invite_code"], name="drop_room_invite_code_uniq"),
            models.CheckConstraint(
                condition=Q(status__in=RoomStatus.values), name="drop_room_status_valid"
            ),
            models.CheckConstraint(condition=Q(version__gte=1), name="drop_room_version_gte_1"),
            models.CheckConstraint(
                condition=Q(status__in=["DRAFT", "CANCELLED"]) | Q(locked_at__isnull=False),
                name="drop_room_locked_at_set",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["SYNCED", "AWAITING_CONFIRM", "PLACING"])
                | Q(synced_to_pay_paise__isnull=False),
                name="drop_room_synced_to_pay_set",
            ),
            models.CheckConstraint(
                condition=Q(payment_method__in=["", "COD", "UPI"]),
                name="drop_room_payment_method_valid",
            ),
            models.UniqueConstraint(
                fields=["host", "drop"],
                condition=~Q(status="CANCELLED"),
                name="drop_room_one_per_host_drop",
            ),
            models.UniqueConstraint(
                fields=["host"],
                condition=Q(
                    status__in=["SYNCED", "AWAITING_CONFIRM", "PLACING", "PENDING_PAYMENT"]
                ),
                name="drop_room_one_cart_holder",
            ),
        ]
        indexes = [
            models.Index(fields=["drop", "status"], name="drop_room_drop_status_idx"),
            models.Index(fields=["status", "created_at"], name="drop_room_status_idx"),
            models.Index(fields=["status", "updated_at"], name="drop_room_status_upd_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.invite_code} {self.status}"


class RoomMember(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(GroupRoom, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="room_memberships"
    )
    is_host = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "user"], name="drop_member_room_user_uniq"),
            models.UniqueConstraint(
                fields=["room"], condition=Q(is_host=True), name="drop_member_one_host"
            ),
        ]
        indexes = [models.Index(fields=["user", "joined_at"], name="drop_member_user_idx")]


class CartLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(GroupRoom, on_delete=models.CASCADE, related_name="lines")
    member = models.ForeignKey(RoomMember, on_delete=models.CASCADE, related_name="lines")
    menu_item_id = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    unit_price_paise = models.PositiveIntegerField()
    quantity = models.PositiveSmallIntegerField()
    is_veg = models.BooleanField(null=True, blank=True)
    # Default variation per group, sent to update_food_cart as variants (live sample finding 2).
    variants = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["member", "menu_item_id"], name="drop_line_member_item_uniq"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1, quantity__lte=20), name="drop_line_quantity_1_20"
            ),
            models.CheckConstraint(
                condition=Q(unit_price_paise__lte=100000), name="drop_line_price_cap"
            ),
        ]
        indexes = [models.Index(fields=["room"], name="drop_line_room_idx")]


class PlacementOutcome(models.TextChoices):
    SENDING = "sending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    AMBIGUOUS = "ambiguous"
    ADOPTED = "adopted"
    SUPERSEDED = "superseded"


class PaymentState(models.TextChoices):
    NONE = "none"
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REFUND_INITIATED = "refund_initiated"
    CART_CHANGED = "cart_changed"
    UNRESOLVED = "unresolved"


class Order(models.Model):
    """One placement attempt. Room.status is the only lifecycle status (ADR 0010)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(GroupRoom, on_delete=models.CASCADE, related_name="orders")
    drop = models.ForeignKey("campus.DropWindow", on_delete=models.PROTECT, related_name="orders")
    seq = models.PositiveSmallIntegerField()
    is_current = models.BooleanField(default=True)
    payment_method = models.CharField(max_length=3, choices=PaymentMethod.choices)
    placement_outcome = models.CharField(
        max_length=12, choices=PlacementOutcome.choices, default=PlacementOutcome.SENDING
    )
    send_count = models.PositiveSmallIntegerField(default=0)
    first_sent_at = models.DateTimeField(null=True, blank=True)
    swiggy_order_id = models.CharField(max_length=64, blank=True)
    paas_id = models.CharField(max_length=128, blank=True)
    cart_id = models.CharField(max_length=128, blank=True)
    echo_lat = models.CharField(max_length=32, blank=True)
    echo_lng = models.CharField(max_length=32, blank=True)
    bridge_url = models.TextField(blank=True)
    payment_state = models.CharField(
        max_length=20, choices=PaymentState.choices, default=PaymentState.NONE
    )
    payment_deadline_at = models.DateTimeField(null=True, blank=True)
    last_payment_check_at = models.DateTimeField(null=True, blank=True)
    confirm_order_called_at = models.DateTimeField(null=True, blank=True)
    pricing_snapshot = models.JSONField(default=dict)
    to_pay_paise = models.PositiveIntegerField()
    items_hash = models.CharField(max_length=64)
    placed_at = models.DateTimeField(null=True, blank=True)
    pickup_code_hash = models.CharField(max_length=64, blank=True)
    pickup_code_ct = models.BinaryField(null=True, blank=True)
    eta_text = models.CharField(max_length=120, blank=True)
    swiggy_status_text = models.CharField(max_length=64, blank=True)
    last_tracked_at = models.DateTimeField(null=True, blank=True)
    track_url = models.CharField(max_length=500, blank=True)
    handed_over_at = models.DateTimeField(null=True, blank=True)
    handed_over_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    reconcile_until = models.DateTimeField(null=True, blank=True)
    last_lookup_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "seq"], name="drop_order_room_seq_uniq"),
            models.UniqueConstraint(
                fields=["room"], condition=Q(is_current=True), name="drop_order_one_current"
            ),
            models.UniqueConstraint(
                fields=["swiggy_order_id"],
                condition=~Q(swiggy_order_id=""),
                name="drop_order_swiggy_id_uniq",
            ),
            models.UniqueConstraint(
                fields=["drop", "pickup_code_hash"],
                condition=~Q(pickup_code_hash="") & Q(handed_over_at__isnull=True),
                name="drop_order_live_code_uniq",
            ),
            models.CheckConstraint(
                condition=Q(to_pay_paise__lte=100000), name="drop_order_to_pay_cap"
            ),
            models.CheckConstraint(
                condition=Q(send_count__gte=0, send_count__lte=2), name="drop_order_send_count_0_2"
            ),
            models.CheckConstraint(
                condition=Q(payment_method__in=["COD", "UPI"]), name="drop_order_method_valid"
            ),
            models.CheckConstraint(
                condition=Q(payment_state__in=PaymentState.values),
                name="drop_order_payment_state_valid",
            ),
            models.CheckConstraint(
                condition=Q(placement_outcome__in=PlacementOutcome.values),
                name="drop_order_outcome_valid",
            ),
            models.CheckConstraint(
                condition=(Q(pickup_code_hash="") & Q(pickup_code_ct__isnull=True))
                | (~Q(pickup_code_hash="") & Q(pickup_code_ct__isnull=False)),
                name="drop_order_code_hash_ct_match",
            ),
            models.CheckConstraint(
                condition=Q(payment_method="UPI") | Q(payment_state="none"),
                name="drop_order_cod_no_payment_state",
            ),
        ]
        indexes = [
            models.Index(fields=["drop", "created_at"], name="drop_order_drop_idx"),
            models.Index(
                fields=["payment_state", "payment_deadline_at"], name="drop_order_payment_idx"
            ),
            models.Index(
                fields=["placement_outcome", "reconcile_until"], name="drop_order_reconcile_idx"
            ),
        ]


class SplitStatus(models.TextChoices):
    DUE = "due"
    MARKED_PAID = "marked_paid"
    CONFIRMED = "confirmed"


class SplitEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="split_entries")
    member = models.ForeignKey(RoomMember, on_delete=models.CASCADE, related_name="split_entries")
    items_subtotal_paise = models.PositiveIntegerField()
    extras_share_signed_paise = models.IntegerField()
    amount_due_paise = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=SplitStatus.choices, default=SplitStatus.DUE)
    marked_paid_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "member"], name="drop_split_order_member"),
            models.CheckConstraint(
                condition=Q(
                    amount_due_paise=models.F("items_subtotal_paise")
                    + models.F("extras_share_signed_paise")
                ),
                name="drop_split_amount_sum",
            ),
            models.CheckConstraint(
                condition=Q(status__in=SplitStatus.values), name="drop_split_status_valid"
            ),
            models.CheckConstraint(
                condition=~Q(status="marked_paid") | Q(marked_paid_at__isnull=False),
                name="drop_split_marked_at",
            ),
            models.CheckConstraint(
                condition=~Q(status="confirmed") | Q(confirmed_at__isnull=False),
                name="drop_split_confirmed_at",
            ),
        ]


class RoomActor(models.TextChoices):
    HOST = "host"
    MEMBER = "member"
    SYSTEM = "system"
    MARSHAL = "marshal"


class RoomStatusEvent(models.Model):
    """Append-only, payload-free status history (M4 KPIs)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(GroupRoom, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    actor = models.CharField(max_length=8, choices=RoomActor.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["room", "created_at"], name="drop_event_room_idx"),
            models.Index(fields=["to_status", "created_at"], name="drop_event_to_idx"),
        ]
