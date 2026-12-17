"""Swiggy cart → our normalised SyncedCartOut snapshot, and the items hash (ADR 0015)."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

    from swiggy.tools import food

FEE_LABELS = {
    "delivery_fee": "Delivery fee",
    "delivery_charge": "Delivery fee",
    "platform_fee": "Platform fee",
    "packaging_fee": "Restaurant packaging",
    "packing_charge": "Restaurant packaging",
    "taxes": "Taxes",
    "gst": "GST",
    "coupon_discount": "Coupon discount",
}


def _subtotal(item: food.CartItem) -> int:
    if item.subtotal_paise is not None:
        return item.subtotal_paise
    return item.final_price_paise or 0


def items_hash(cart: food.Cart) -> str:
    rows = sorted([i.menu_item_id, i.quantity, _subtotal(i)] for i in cart.items)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def fee_label(key: str) -> str:
    return FEE_LABELS.get(key, key.replace("_", " ").capitalize())


def build(
    cart: food.Cart, now: datetime, *, titles: dict[str, str] | None = None
) -> dict[str, Any] | None:
    """None when the cart has no items or no to_pay (nothing to show or confirm)."""
    pricing = cart.pricing
    if pricing is None or cart.is_empty:
        return None
    items = [
        {
            "menu_item_id": i.menu_item_id,
            "name": (i.name or i.menu_item_id)[:200],
            "quantity": i.quantity,
            "subtotal_paise": _subtotal(i),
        }
        for i in cart.items
    ]
    item_total = pricing.item_total_paise
    coupon = cart.coupon
    coupon_out = None
    if coupon is not None and coupon.coupon_code:
        coupon_out = {
            "code": coupon.coupon_code,
            "title": (titles or {}).get(coupon.coupon_code),
            "discount_paise": coupon.coupon_discount_paise or 0,
            "state": coupon.state,
        }
    return {
        "synced_at": now.isoformat(),
        "items": items,
        "pricing": {
            "item_total_paise": item_total
            if item_total is not None
            else sum(i["subtotal_paise"] for i in items),
            "item_total_basis": pricing.item_total_basis,
            "fees": [
                {"key": k, "label": fee_label(k), "amount_paise": v}
                for k, v in pricing.fees_paise().items()
            ],
            "to_pay_paise": pricing.to_pay_paise,
        },
        "coupon": coupon_out,
        "cart_id": cart.cart_id,
    }


def applied_code(snapshot: dict[str, Any]) -> str:
    coupon = snapshot.get("coupon")
    return str(coupon["code"]) if coupon and coupon["state"] == "applied" else ""
