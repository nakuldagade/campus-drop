"""check_payment_status and confirm_order, shared by Food, Dineout and Scenes.

check_payment_status is instant (live 2026-12-16). Default: PENDING for `polls_to_success` polls,
then SUCCESS (auto-confirmed, `confirmed: true`). Planned outcomes come from scenarios active at
place time or at poll time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fake_mcp.domain import ToolFailureError
from fake_mcp.domain.food import planned_outcome

if TYPE_CHECKING:
    from fake_mcp.domain import CallContext, Handler
    from fake_mcp.domain.world import Order, Payment

SETTLED_ORDER_STATUS = {"food": "PLACED", "dineout": "CONFIRMED", "scenes": "CONFIRMED"}


def _settle(payment: Payment, order: Order, status: str, now: float) -> None:
    payment.status = status
    if status == "SUCCESS" and payment.confirmed:
        order.status = SETTLED_ORDER_STATUS[order.server]
        order.track_start = now
    elif status == "FAILED":
        order.status = "PAYMENT_FAILED"
    elif status in {"REFUND-INITIATED", "CART_CHANGED"}:
        order.status = "CANCELLED"


def _lookup(args: dict[str, Any], ctx: CallContext, *, by: str) -> tuple[Payment, Order]:
    world = ctx.world
    if by == "paas":
        payment = world.payments.get(args["paasId"])
    else:
        payment = next((p for p in world.payments.values() if p.order_id == args["orderId"]), None)
    if payment is None or payment.server != ctx.server:
        raise ToolFailureError("Invalid paasId" if by == "paas" else "Invalid orderId")
    if "orderId" in args and args["orderId"] != payment.order_id:
        raise ToolFailureError("orderId does not match paasId")
    if ctx.server == "food" and "cartId" in args and args["cartId"] != payment.cart_id:
        raise ToolFailureError("cartId does not match the order")
    return payment, world.orders[payment.order_id]


def check_payment_status(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    payment, order = _lookup(args, ctx, by="paas")
    payment.polls += 1
    planned = payment.forced or planned_outcome(ctx) or payment.planned
    if ctx.has("cart_changed") and ctx.server == "food":
        planned = "CART_CHANGED"
    if payment.status == "PENDING":
        if planned in {"FAILED", "REFUND-INITIATED", "CART_CHANGED"}:
            _settle(payment, order, planned, ctx.now)
        elif planned == "SUCCESS" or (planned != "STUCK" and payment.polls > ctx.polls_to_success):
            payment.confirmed = planned != "NEEDS_CONFIRM"
            _settle(payment, order, "SUCCESS", ctx.now)
    out: dict[str, Any] = {
        "status": payment.status,
        "paasId": payment.paas_id,
        "orderId": payment.order_id,
        "confirmed": payment.confirmed,
    }
    if payment.status == "SUCCESS" and not payment.confirmed:
        out["requiresConfirmation"] = True
    return out


def confirm_order(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    payment, order = _lookup(args, ctx, by="order")
    if payment.status in {"FAILED", "REFUND-INITIATED", "CART_CHANGED"}:
        raise ToolFailureError("Payment failed; the order cannot be confirmed")
    already = payment.confirmed
    if payment.status == "PENDING" and (payment.planned or planned_outcome(ctx)) == "STUCK":
        return {"status": "PENDING", "orderId": order.order_id, "confirmed": False}
    payment.confirmed = True
    _settle(payment, order, "SUCCESS", ctx.now)
    return {
        "status": "CONFIRMED",
        "orderId": order.order_id,
        "confirmed": True,
        "alreadyConfirmed": already,
    }


HANDLERS: dict[str, Handler] = {
    "check_payment_status": check_payment_status,
    "confirm_order": confirm_order,
}
