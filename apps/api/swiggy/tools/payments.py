"""check_payment_status / confirm_order, shared by Food, Dineout and Scenes (ADR 0016).

check_payment_status is instant (live 2026-12-16). Both tools are "safe": confirm_order is
idempotent on live. Echo rules (live finding 2): orderId, addressId and cartId for Food, plus
lat/lng only if the place response returned them; Dineout/Scenes confirm with paasId.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import AliasChoices, Field

from swiggy.tools import ToolModel, parse, tool

if TYPE_CHECKING:
    from swiggy.client import SwiggyMcp

CHECK = {s: tool(s, "check_payment_status", "safe") for s in ("food", "dineout", "scenes")}
CONFIRM = {s: tool(s, "confirm_order", "safe") for s in ("food", "dineout", "scenes")}


def _f(*names: str, default: Any = None) -> Any:
    return Field(default=default, validation_alias=AliasChoices(*names))


PaymentState = Literal[
    "pending", "paid", "failed", "refund_initiated", "cancelled", "cart_changed", "unknown"
]
_PAYMENT_STATES: dict[str, PaymentState] = {
    "SUCCESS": "paid",
    "PAID": "paid",
    "PENDING": "pending",
    "FAILED": "failed",
    "FAILURE": "failed",
    "REFUND-INITIATED": "refund_initiated",
    "REFUND_INITIATED": "refund_initiated",
    "CANCELLED": "cancelled",
    "CART_CHANGED": "cart_changed",
}


class PaymentStatus(ToolModel):
    status: str = "UNKNOWN"
    confirmed: bool | None = None
    requires_confirmation: bool = _f(
        "requiresConfirmation", "requires_confirmation", "needsConfirmation", default=False
    )
    polling_interval_ms: int | None = _f("pollingIntervalInMs")

    @property
    def state(self) -> PaymentState:
        return _PAYMENT_STATES.get(self.status.strip().upper(), "unknown")


class ConfirmResult(ToolModel):
    status: str = "UNKNOWN"
    confirmed: bool | None = None


@dataclass(frozen=True)
class PaymentHandles:
    """Echo fields from the place response (live finding 2). lat/lng only if returned."""

    server: Literal["food", "dineout", "scenes"]
    paas_id: str
    order_id: str
    address_id: str | None = None
    cart_id: str | None = None
    echo_lat: str | None = None
    echo_lng: str | None = None

    def check_args(self) -> dict[str, Any]:
        args: dict[str, Any] = {"paasId": self.paas_id, "orderId": self.order_id}
        if self.server == "food":
            args.update(addressId=self.address_id, cartId=self.cart_id)
            if self.echo_lat is not None and self.echo_lng is not None:
                args.update(lat=float(self.echo_lat), lng=float(self.echo_lng))
        return args

    def confirm_args(self) -> dict[str, Any]:
        args = self.check_args()
        if self.server != "food":
            return {"orderId": self.order_id, "paasId": self.paas_id}
        args.pop("paasId", None)
        return args


async def check_payment_status(mcp: SwiggyMcp, handles: PaymentHandles) -> PaymentStatus:
    ref = CHECK[handles.server]
    payload = await ref.call(mcp, handles.check_args())
    return parse(PaymentStatus, payload, tool_name=ref.name)


async def confirm_order(mcp: SwiggyMcp, handles: PaymentHandles) -> ConfirmResult:
    """Idempotent (live). Only when the status asks, or once at the cap (ADR 0016)."""
    ref = CONFIRM[handles.server]
    payload = await ref.call(mcp, handles.confirm_args())
    return parse(ConfirmResult, payload, tool_name=ref.name)
