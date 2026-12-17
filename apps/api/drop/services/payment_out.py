"""PaymentOut view of a UPI attempt, with fixed copy per state (ADR 0016)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings

from drop.models import PaymentMethod, PaymentState

if TYPE_CHECKING:
    from drop.models import Order

MESSAGES = {
    PaymentState.PENDING: "Waiting for your UPI payment.",
    PaymentState.PAID: "Payment received. Order placed.",
    PaymentState.FAILED: "Payment failed. No order was placed. You can try again.",
    PaymentState.REFUND_INITIATED: "Payment refunded by Swiggy. No order was placed.",
    PaymentState.CANCELLED: "Order cancelled. If you paid, Swiggy will refund you.",
    PaymentState.CART_CHANGED: "Your cart changed before payment. Review and place again.",
    PaymentState.UNRESOLVED: (
        "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice."
    ),
}
ADOPTED_MESSAGE = "Finish payment in the Swiggy app. Don't pay twice."


def payment_out(order: Order) -> dict[str, Any] | None:
    """None for COD or before the payment exists."""
    if order.payment_method != PaymentMethod.UPI or order.payment_state == PaymentState.NONE:
        return None
    value = PaymentState(order.payment_state)
    pending = value == PaymentState.PENDING
    adopted = value == PaymentState.UNRESOLVED and not order.paas_id
    return {
        "state": value.value,
        "bridge_url": (order.bridge_url or None) if pending else None,
        "next_poll_after_ms": settings.PAYMENT_POLL_MIN_MS if pending else None,
        "deadline_at": order.payment_deadline_at,
        "message": ADOPTED_MESSAGE if adopted else MESSAGES[value],
    }
