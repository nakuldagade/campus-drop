"""Parsing of tool payloads into typed models (no network, no DB).

Payloads come from the fake MCP domain itself (the shapes our fixtures define) plus hand-written
alternative shapes (snake_case keys, string amounts, missing fields) for tolerance.
"""

from __future__ import annotations

import importlib
import sys
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swiggy import retry
from swiggy.errors import SwiggyClientError, SwiggyUpstreamError
from swiggy.tests.conftest import FAKE_MCP_DIR
from swiggy.tools import TOOLS, dineout, parse, scenes, unwrap
from swiggy.tools import food as f
from swiggy.tools.money import CART_CAP_PAISE, to_paise, within_cap
from swiggy.tools.payments import PaymentHandles, PaymentStatus

if str(FAKE_MCP_DIR) not in sys.path:
    sys.path.insert(0, str(FAKE_MCP_DIR))
domain = importlib.import_module("fake_mcp.domain")
world_module = importlib.import_module("fake_mcp.domain.world")

CAMPUS = "addr-fixture-campus-gate1"
BIRYANI = "rest-fx-biryani"


class Fake:
    def __init__(self, server: str = "food") -> None:
        self.world = world_module.World()
        self.server = server

    def __call__(self, tool: str, *scenarios: str, **args: Any) -> dict[str, Any]:
        ctx = domain.CallContext(self.server, self.world, frozenset(scenarios), 1_766_000_000.0)
        return {"success": True, "data": domain.dispatch(tool, args, ctx)}


def fill(fake: Fake) -> dict[str, Any]:
    return fake(
        "update_food_cart",
        restaurantId=BIRYANI,
        addressId=CAMPUS,
        cartItems=[{"menu_item_id": "item-fx-veg-biryani", "quantity": 2}],
    )


# ---------------------------------------------------------------------------------- money
@pytest.mark.parametrize(
    ("value", "paise"),
    [(249, 24900), (249.5, 24950), ("1,249.50", 124950), ("₹ 12", 1200), (Decimal("0.01"), 1)],
)
def test_to_paise(value: Any, paise: int) -> None:
    assert to_paise(value) == paise


@pytest.mark.parametrize("value", [True, None, "abc", float("nan"), float("inf"), 12.345, ""])
def test_to_paise_rejects(value: Any) -> None:
    with pytest.raises(SwiggyClientError):
        to_paise(value)


@given(st.integers(min_value=0, max_value=10_000_000))
def test_to_paise_roundtrips_two_decimal_rupees(paise: int) -> None:
    assert to_paise(f"{paise / 100:.2f}") == paise
    assert to_paise(paise / 100) == paise


def test_cap_is_our_thousand_rupees() -> None:
    assert CART_CAP_PAISE == 100_000
    assert within_cap(100_000)
    assert not within_cap(100_001)


# ---------------------------------------------------------------------------------- retry classes
def test_every_wrapper_declares_its_retry_class() -> None:
    assert dineout.SERVER and scenes.SERVER  # importing registers their refs
    never = {name for (_, name), ref in TOOLS.items() if ref.retry_class == "never"}
    assert never == {"place_food_order", "book_table", "place_event_order"}
    for (_, name), ref in TOOLS.items():
        assert ref.retry_class == retry.retry_class_for(name), name


# ---------------------------------------------------------------------------------- envelope
def test_unwrap_and_parse_failures() -> None:
    assert unwrap({"a": 1}) == {"a": 1}
    assert unwrap({"success": True, "data": {"b": 2}}) == {"b": 2}
    with pytest.raises(SwiggyUpstreamError):
        unwrap("text")
    with pytest.raises(SwiggyUpstreamError):
        parse(f.Cart, {"items": "not-a-list"}, tool_name="get_food_cart")


# ---------------------------------------------------------------------------------- food
def test_addresses() -> None:
    page = parse(f.AddressPage, Fake()("get_addresses"), tool_name="get_addresses")
    campus = next(a for a in page.addresses if a.id == CAMPUS)
    assert campus.lat is not None
    assert campus.summary.startswith("Near Gate 1")
    assert page.default_address_id != CAMPUS
    assert page.pagination.has_more is False
    alt = parse(
        f.AddressPage,
        {"addresses": [{"addressId": "a1", "address": "x" * 100}], "pagination": {"page": 2}},
        tool_name="get_addresses",
    )
    assert alt.addresses[0].id == "a1"
    assert len(alt.addresses[0].summary) == 80


def test_restaurant_search() -> None:
    out = parse(
        f.RestaurantSearch,
        Fake()("search_restaurants", query="zzz", addressId=CAMPUS),
        tool_name="search_restaurants",
    )
    by_id = {r.id: r for r in out.restaurants}
    assert by_id[BIRYANI].is_open
    assert by_id[BIRYANI].eta_text == "23-33 MINS"  # live deliveryTimeRange wins
    assert by_id[BIRYANI].delivery_time_minutes == 28
    assert not by_id["rest-fx-momo"].is_open
    assert by_id["rest-fx-pizza"].distance_km == 6.8
    assert out.available_filters
    bare = f.Restaurant.model_validate(
        {"restaurantId": "r", "name": "n", "sla": {"deliveryTime": 9}}
    )
    assert (bare.is_open, bare.eta_text) == (False, "9 mins")
    assert f.Restaurant.model_validate({"id": "r", "name": "n"}).eta_text is None


def test_live_menu_category_is_titled_not_named() -> None:
    """Live get_restaurant_menu calls a category `title` (found in the first live run)."""
    payload = {
        "restaurant": {"id": "r1", "name": "R", "isOpen": True},
        "categories": [
            {
                "title": "Recommended",
                "items": [{"id": "i1", "name": "Dish", "price": 19900, "inStock": 1}],
                "totalItems": 1,
                "hasMoreItems": False,
            }
        ],
        "page": 1,
        "pageSize": 8,
        "hasMore": False,
    }
    menu = parse(f.Menu, payload, tool_name="get_restaurant_menu")
    assert [(label, item.id) for label, item in menu.flat_items()] == [("Recommended", "i1")]
    # The menu's restaurant carries a boolean `isOpen`, not `availabilityStatus`.
    assert menu.restaurant is not None
    assert menu.restaurant.is_open
    closed = f.Restaurant.model_validate({"id": "r", "name": "n", "isOpen": False})
    assert not closed.is_open


def test_menu_flattening_and_orderable() -> None:
    fake = Fake()
    menu = parse(
        f.Menu,
        fake("get_restaurant_menu", restaurantId=BIRYANI, addressId=CAMPUS, pageSize=8),
        tool_name="get_restaurant_menu",
    )
    flat = {item.id: (label, item) for label, item in menu.flat_items()}
    assert flat["item-fx-paneer-tikka"][0] == "Starters · Tandoor"
    chicken = flat["item-fx-chk-biryani"][1]
    assert chicken.price_paise == 24900
    assert chicken.default_variants() is None  # Portion group has no default
    assert not chicken.orderable
    assert chicken.addons[0].choices[0].price_paise == 3000
    veg = flat["item-fx-veg-biryani"][1]
    assert veg.orderable
    assert veg.default_line(2).to_arg() == {"menu_item_id": "item-fx-veg-biryani", "quantity": 2}
    assert not flat["item-fx-kebab"][1].orderable  # out of stock
    assert menu.restaurant is not None
    assert menu.restaurant.is_open
    search = parse(
        f.MenuSearch,
        fake("search_menu", query="chaas"),
        tool_name="search_menu",
    )
    chaas = search.items[0]
    assert chaas.restaurant_id == "rest-fx-thali"
    assert chaas.orderable  # the Spice group has an in-stock default (Mild)
    assert chaas.default_variants() == (("grp-spice", "var-mild"),)
    assert chaas.default_line(1).to_arg()["variants"] == [
        {"group_id": "grp-spice", "variation_id": "var-mild"}
    ]
    unknown = f.MenuItem.model_validate(
        {"itemId": "x", "name": "n", "price": "120", "variantsV2": [{"groupId": "g"}]}
    )
    assert not unknown.orderable  # variantsV2 not seen live: never auto-ordered
    assert unknown.in_stock is False  # inStock absent = not available
    assert not f.MenuItem.model_validate({"id": "y", "name": "n", "price": 10}).orderable
    priced = f.MenuItem.model_validate(
        {
            "id": "z",
            "name": "n",
            "price": 100,
            "inStock": 1,
            "variations": [
                {"id": "a", "groupId": "g", "default": 1, "inStock": 1, "price": 15.5},
                {"id": "b", "groupId": "g", "inStock": 1, "price": 40},
            ],
        }
    )
    assert priced.orderable
    assert priced.default_price_paise == 11550
    addon_needed = priced.model_copy(
        update={"addons": [f.AddonGroup.model_validate({"groupId": "x", "minAddons": 1})]}
    )
    assert not addon_needed.orderable


def test_cart_pricing_coupon_and_basis() -> None:
    fake = Fake()
    cart = parse(f.Cart, fill(fake), tool_name="update_food_cart")
    assert cart.quantities() == {"item-fx-veg-biryani": 2}
    assert cart.items[0].subtotal_paise == 39800
    assert cart.pricing is not None
    assert cart.to_pay_paise == to_paise(398 + 25 + 10 + 15 + 19.9)
    assert cart.pricing.item_total_basis == "pre_discount"
    assert cart.pricing.fees_paise() == {
        "delivery_fee": 2500,
        "platform_fee": 1000,
        "packaging_fee": 1500,
        "taxes": 1990,
    }
    assert cart.coupon is not None
    assert cart.coupon.state == "suggested"  # coupon_discount 0: never shown as applied
    applied = parse(
        f.Cart,
        fake("apply_food_coupon", couponCode="FAKEWELCOME", addressId=CAMPUS),
        tool_name="apply_food_coupon",
    )
    assert applied.coupon is not None
    assert (applied.coupon.state, applied.coupon.coupon_discount_paise) == ("applied", 6000)
    empty = parse(
        f.Cart,
        fake("flush_food_cart") and fake("get_food_cart", addressId=CAMPUS),
        tool_name="get_food_cart",
    )
    assert empty.is_empty
    assert empty.to_pay_paise == 0
    alt = f.Cart.model_validate(
        {
            "items": [{"menuItemId": "i", "quantity": 1}, {"menu_item_id": "i", "quantity": 2}],
            "pricing": {"toPay": "100.50", "item_total_strike_off": True, "note": "x", "on": True},
        }
    )
    assert alt.quantities() == {"i": 3}
    assert alt.to_pay_paise == 10050
    assert alt.pricing is not None
    assert alt.pricing.item_total_basis == "post_discount"
    assert alt.pricing.fees_paise() == {}
    assert f.Pricing.model_validate({"to_pay": 1}).item_total_basis == "unknown"
    assert f.Cart.model_validate({}).to_pay_paise is None
    assert f.Cart.model_validate({}).coupon is None


def test_coupons_cod_filtering() -> None:
    fake = Fake()
    fill(fake)
    coupons = parse(
        f.CouponList,
        fake("fetch_food_coupons", restaurantId=BIRYANI, addressId=CAMPUS),
        tool_name="fetch_food_coupons",
    )
    codes = {c.coupon_code for c in coupons.all()}
    assert codes == {"FAKEWELCOME", "FAKEUPI50", "FAKEBIG", "FAKEMYSTERY"}
    cod, hidden = coupons.for_method("COD")
    assert {c.coupon_code for c in cod} == {"FAKEWELCOME", "FAKEBIG"}
    assert hidden == 2  # UPI-only and unknown validity
    upi, none_hidden = coupons.for_method("UPI")
    assert (len(upi), none_hidden) == (4, 0)
    best = coupons.best("UPI")
    assert best is not None
    assert best.coupon_code == "FAKEWELCOME"  # highest returned discount among applicable
    assert coupons.best("COD") is not None
    assert f.CouponList.model_validate({}).best("COD") is None


def test_payment_options() -> None:
    fake = Fake()
    empty = parse(f.PaymentOptions, fake("get_payment_options", addressId=CAMPUS), tool_name="x")
    assert (empty.all_methods, empty.agentic_payment_eligible) == ([], False)  # live: no cart
    assert empty.payment_amount_paise is None
    assert empty.place_order_tool_name == "place_food_order"
    fill(fake)
    opts = parse(f.PaymentOptions, fake("get_payment_options", addressId=CAMPUS), tool_name="x")
    assert opts.upi_qr_available
    assert [m.id for m in opts.upi_apps] == ["fixture_upi_app_a", "fixture_upi_app_b"]
    assert opts.cod_available
    no_upi = parse(
        f.PaymentOptions,  # cart still filled
        fake("get_payment_options", "upi_unavailable", addressId=CAMPUS),
        tool_name="x",
    )
    assert not no_upi.upi_qr_available
    assert no_upi.upi_apps == []
    assert f.PaymentOptions.model_validate({"cod": True}).cod_available
    assert not f.PaymentOptions.model_validate({}).cod_available
    assert not f.PaymentOptions.model_validate({"cod": {"available": False}}).cod_available


def test_place_results() -> None:
    fake = Fake()
    fill(fake)
    cod = parse(
        f.PlaceResult,
        fake("place_food_order", addressId=CAMPUS, paymentMethod="Cash"),
        tool_name="place_food_order",
    )
    assert cod.status == "PLACED"
    assert not cod.pending_payment
    assert cod.echo_lat is None
    fill(fake)
    upi = parse(
        f.PlaceResult,
        fake("place_food_order", addressId=CAMPUS, paymentMethod="UPI", generateUPIQR=True),
        tool_name="place_food_order",
    )
    assert upi.pending_payment
    assert upi.paas_id
    assert upi.echo_lat == "19.1072"
    assert upi.max_poll_ms == 300000
    assert upi.to_pay_paise is not None
    implicit = f.PlaceResult.model_validate({"status": "INITIATED", "paasId": "p"})
    assert implicit.pending_payment


def test_payment_status_and_handles() -> None:
    states = {
        s: PaymentStatus.model_validate({"status": s}).state
        for s in (
            "SUCCESS",
            "paid",
            "PENDING",
            "FAILED",
            "REFUND-INITIATED",
            "refund_initiated",
            "CANCELLED",
            "CART_CHANGED",
            "weird",
        )
    }
    assert states == {
        "SUCCESS": "paid",
        "paid": "paid",
        "PENDING": "pending",
        "FAILED": "failed",
        "REFUND-INITIATED": "refund_initiated",
        "refund_initiated": "refund_initiated",
        "CANCELLED": "cancelled",
        "CART_CHANGED": "cart_changed",
        "weird": "unknown",
    }
    assert PaymentStatus.model_validate(
        {"status": "SUCCESS", "requiresConfirmation": True}
    ).requires_confirmation
    food = PaymentHandles("food", "p", "o", "a", "c", "19.1", "72.8")
    assert food.check_args() == {
        "paasId": "p",
        "orderId": "o",
        "addressId": "a",
        "cartId": "c",
        "lat": 19.1,
        "lng": 72.8,
    }
    assert food.confirm_args() == {
        "orderId": "o",
        "addressId": "a",
        "cartId": "c",
        "lat": 19.1,
        "lng": 72.8,
    }
    no_coords = PaymentHandles("food", "p", "o", "a", "c")
    assert "lat" not in no_coords.check_args()
    dineout = PaymentHandles("dineout", "p", "o")
    assert dineout.check_args() == {"paasId": "p", "orderId": "o"}
    assert dineout.confirm_args() == {"orderId": "o", "paasId": "p"}


def test_orders_and_tracking() -> None:
    fake = Fake()
    fill(fake)
    fake("place_food_order", addressId=CAMPUS, paymentMethod="Cash")
    orders = parse(
        f.FoodOrders, fake("get_food_orders", addressId=CAMPUS, activeOnly=True), tool_name="x"
    )
    order = orders.orders[0]
    assert order.restaurant_id == BIRYANI
    assert order.total_paise is not None
    assert order.placed_at is not None
    assert order.placed_at.timestamp() == 1_766_000_000
    assert not order.looks_payment_pending
    details = parse(
        f.FoodOrderDetails, fake("get_food_order_details", orderId=order.order_id), tool_name="x"
    )
    assert details.items
    track = parse(f.Tracking, fake("track_food_order", orderId=order.order_id), tool_name="x")
    assert track.orders[0].order_status == "PLACED"
    assert track.orders[0].eta_text
    for raw, expected in [
        (1_766_000_000_000, 1_766_000_000.0),
        ("2026-12-16T10:00:00+05:30", 1_797_395_400.0),
    ]:
        parsed = f.FoodOrder.model_validate({"orderId": "o", "placedAt": raw}).placed_at
        assert parsed is not None
        assert parsed.timestamp() == expected
    for raw in ("2026-12-16T10:00:00", "garbage", True, None, [1]):
        assert f.FoodOrder.model_validate({"orderId": "o", "placedAt": raw}).placed_at is None
    pending = f.FoodOrder.model_validate({"orderId": "o", "status": "PENDING_PAYMENT"})
    assert pending.looks_payment_pending


def test_cart_line_arguments() -> None:
    plain = f.CartLineIn("i", 2)
    assert plain.to_arg() == {"menu_item_id": "i", "quantity": 2}
    full = f.CartLineIn(
        "i", 1, variants=(("g", "v"),), variants_v2=(("g2", "v2"),), addons=(("ga", "c"),)
    )
    assert full.to_arg() == {
        "menu_item_id": "i",
        "quantity": 1,
        "variants": [{"group_id": "g", "variation_id": "v"}],
        "variantsV2": [{"group_id": "g2", "variation_id": "v2"}],
        "addons": [{"group_id": "ga", "choice_id": "c"}],
    }
