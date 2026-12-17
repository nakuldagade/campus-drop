"""Stateful fake behaviour: Food, payments, tracking, Dineout and Scenes, plus scenarios."""

from __future__ import annotations

from typing import Any

import pytest

from fake_mcp.domain import CallContext, ToolFailureError, dispatch
from fake_mcp.domain.world import World

CAMPUS = "addr-fixture-campus-gate1"
BIRYANI = "rest-fx-biryani"
THALI = "rest-fx-thali"
NOW = 1_766_000_000.0


class Session:
    """Drive handlers directly for one fake user."""

    def __init__(self, server: str = "food", world: World | None = None) -> None:
        self.server = server
        self.world = world or World()
        self.now = NOW

    def __call__(self, tool: str, scenarios: tuple[str, ...] = (), **args: Any) -> dict[str, Any]:
        ctx = CallContext(self.server, self.world, frozenset(scenarios), self.now)
        out = dispatch(tool, args, ctx)
        assert out is not None
        return out

    def on(self, server: str) -> Session:
        other = Session(server, self.world)
        other.now = self.now
        return other


def fill_cart(s: Session, rest: str = BIRYANI, **extra: Any) -> dict[str, Any]:
    items = extra.pop("items", [{"menu_item_id": "item-fx-veg-biryani", "quantity": 2}])
    return s("update_food_cart", restaurantId=rest, cartItems=items, addressId=CAMPUS, **extra)


# ---------------------------------------------------------------------------------- Food reads
def test_search_has_open_closed_unavailable_and_metadata() -> None:
    s = Session()
    out = s("search_restaurants", query="zzz-no-match", addressId=CAMPUS)
    statuses = {r["availabilityStatus"] for r in out["restaurants"]}
    assert statuses == {"OPEN", "CLOSED", "UNAVAILABLE"}
    first = out["restaurants"][0]
    assert {"distanceKm", "avgRating", "deliveryTimeRange", "costForTwo"} <= set(first)
    assert "isPureVeg" not in first  # live: no restaurant-level veg flag
    assert first["costForTwo"].startswith("₹")
    assert out["nextOffset"] is None
    assert out["hasMore"] is False
    veg = s("search_restaurants", query="a", filters=["filter-pure-veg"], sortKey="sort-distance")
    assert {r["id"] for r in veg["restaurants"]} <= {
        "rest-fx-thali",
        "rest-fx-sandwich",
        "rest-fx-dosa",
    }
    dists = [r["distanceKm"] for r in veg["restaurants"]]
    assert dists == sorted(dists)
    assert s("search_restaurants", query="biryani")["restaurants"][0]["id"] == BIRYANI
    closed = s("search_restaurants", ("closed_restaurant",), query="biryani")
    assert closed["restaurants"][0]["availabilityStatus"] == "CLOSED"


def test_menu_pages_variants_and_stock() -> None:
    s = Session()
    menu = s("get_restaurant_menu", restaurantId=BIRYANI, addressId=CAMPUS, pageSize=1)
    assert menu["hasMore"] is True
    assert len(menu["categories"]) == 1
    chicken = menu["categories"][0]["items"][0]
    assert chicken["priceModel"] == "additive"
    assert chicken["variations"][1] == {
        "name": "Full",
        "id": "var-full",
        "groupId": "grp-portion",
        "isVeg": False,
        "price": 90.0,
        "inStock": 1,
    }
    assert not any("default" in v for v in chicken["variations"])
    assert chicken["addons"][0]["choices"][0]["id"] == "choice-raita"
    page2 = s("get_restaurant_menu", restaurantId=BIRYANI, addressId=CAMPUS, page=2, pageSize=1)
    tandoor = page2["categories"][0]["subcategories"][0]["items"]
    assert any("inStock" not in i for i in tandoor)  # live: absent means not in stock
    oos = s("get_restaurant_menu", ("item_out_of_stock",), restaurantId=BIRYANI, addressId=CAMPUS)
    assert "inStock" not in oos["categories"][0]["items"][1]
    with pytest.raises(ToolFailureError, match="restaurantId"):
        s("get_restaurant_menu", restaurantId="nope", addressId=CAMPUS)
    with pytest.raises(ToolFailureError, match="addressId"):
        s("get_restaurant_menu", restaurantId=BIRYANI, addressId="nope")


def test_search_menu_veg_filter_and_legacy_variations() -> None:
    s = Session()
    out = s("search_menu", query="thali", vegFilter=1)
    assert out["items"]
    assert all(i["isVeg"] for i in out["items"])
    chaas = s("search_menu", query="chaas", restaurantIdOfAddedItem=THALI)["items"][0]
    assert chaas["variations"][0]["default"] == 1
    assert "price" not in chaas["variations"][0]  # ₹0 variations carry no price
    assert "inStock" not in chaas["variations"][1]
    assert chaas["restaurant_id"] == THALI
    grill = s("search_menu", query="grilled")["items"][0]
    assert grill["addons"][0]["minAddons"] == 1
    assert s("search_menu", query="biryani", vegFilter=1)["items"][0]["isVeg"] is True


def test_addresses_campus_and_default() -> None:
    s = Session()
    out = s("get_addresses")
    ids = [a["id"] for a in out["addresses"]]
    assert CAMPUS in ids
    assert out["defaultAddressId"] != CAMPUS
    assert out["pagination"] == {
        "page": 1,
        "pageSize": 10,
        "total": 2,
        "totalPages": 1,
        "hasMore": False,
    }
    assert out["resolution"]["needsUserClarification"] is True
    chosen = s("get_addresses", selectedAddressId=CAMPUS, pageSize=1)
    assert chosen["defaultAddressId"] == CAMPUS
    assert chosen["resolution"]["resolutionSource"] == "explicit"
    assert chosen["pagination"]["hasMore"] is True
    empty = s("get_addresses", ("no_saved_address",))
    assert empty["addresses"] == []
    assert "defaultAddressId" not in empty
    assert empty["resolution"]["resolutionSource"] == "no_saved_address"


# ---------------------------------------------------------------------------------- Food cart
def test_cart_pricing_and_suggested_coupon() -> None:
    s = Session()
    cart = fill_cart(s)
    pricing = cart["pricing"]
    assert pricing["item_total"] == 398.0
    assert pricing["item_total_strike_off"] is False
    assert pricing["taxes"] == 19.9
    assert pricing["to_pay"] == round(398 + 25 + 10 + 15 + 19.9, 2)
    assert cart["offers"]["coupon_applied"] == {"coupon_code": "FAKEWELCOME", "coupon_discount": 0}
    assert s("get_food_cart", addressId=CAMPUS) == cart


def test_cart_variants_addons_and_replacement() -> None:
    s = Session()
    items = [
        {
            "menu_item_id": "item-fx-chk-biryani",
            "quantity": 1,
            "variants": [{"group_id": "grp-portion", "variation_id": "var-full"}],
            "addons": [{"group_id": "grp-sides", "choice_id": "choice-raita"}],
        },
        {"menu_item_id": "item-fx-gulab", "quantity": 0},
    ]
    cart = fill_cart(s, items=items)
    assert cart["items"][0]["subtotal"] == 249 + 90 + 30
    assert cart["items"][0]["valid_addons"][0]["name"] == "Fixture Raita"
    first_id = cart["cartId"]
    same = fill_cart(s)
    assert same["cartId"] == first_id
    other = fill_cart(s, rest=THALI, items=[{"menu_item_id": "item-fx-mini-thali", "quantity": 1}])
    assert other["cartId"] != first_id
    assert [i["menu_item_id"] for i in other["items"]] == ["item-fx-mini-thali"]
    legacy = [
        {
            "menu_item_id": "item-fx-chaas",
            "quantity": 1,
            "variants": [{"group_id": "grp-spice", "variation_id": "var-hot"}],
        }
    ]
    assert fill_cart(s, rest=THALI, items=legacy)["items"][0]["subtotal"] == 39.0
    assert s("flush_food_cart") == {"flushed": True}
    assert s("get_food_cart", addressId=CAMPUS)["items"] == []


@pytest.mark.parametrize(
    ("items", "rest", "scenarios", "message"),
    [
        ([{"menu_item_id": "nope", "quantity": 1}], BIRYANI, (), "menu_item_id"),
        ([{"menu_item_id": "item-fx-kebab", "quantity": 1}], BIRYANI, (), "out of stock"),
        (
            [{"menu_item_id": "item-fx-veg-biryani", "quantity": 1}],
            BIRYANI,
            ("item_out_of_stock",),
            "out of stock",
        ),
        ([{"menu_item_id": "item-fx-momo", "quantity": 1}], "rest-fx-momo", (), "closed"),
        (
            [{"menu_item_id": "item-fx-veg-biryani", "quantity": 1}],
            BIRYANI,
            ("closed_restaurant",),
            "closed",
        ),
        (
            [
                {
                    "menu_item_id": "item-fx-veg-biryani",
                    "quantity": 1,
                    "variantsV2": [{"group_id": "grp-size", "variation_id": "bad"}],
                }
            ],
            BIRYANI,
            (),
            "variation",
        ),
        (
            [
                {
                    "menu_item_id": "item-fx-veg-biryani",
                    "quantity": 1,
                    "addons": [{"group_id": "g", "choice_id": "bad"}],
                }
            ],
            BIRYANI,
            (),
            "addon",
        ),
    ],
)
def test_cart_rejections(
    items: list[dict[str, Any]], rest: str, scenarios: tuple[str, ...], message: str
) -> None:
    s = Session()
    with pytest.raises(ToolFailureError, match=message):
        s("update_food_cart", scenarios, restaurantId=rest, cartItems=items)


def test_coupons_fetch_and_apply() -> None:
    s = Session()
    fill_cart(s)
    coupons = s("fetch_food_coupons", restaurantId=BIRYANI, addressId=CAMPUS)
    best = coupons["bestCoupons"][0]
    assert best["applicable"] is True
    assert best["codApplicable"] is True
    assert coupons["paymentOffers"][0]["codApplicable"] is False
    assert coupons["moreOffers"][0]["applicable"] is False
    only = s("fetch_food_coupons", restaurantId=BIRYANI, addressId=CAMPUS, couponCode="FAKEBIG")
    assert only["bestCoupons"] == []
    cart = s("apply_food_coupon", couponCode="FAKEWELCOME", addressId=CAMPUS)
    assert cart["offers"]["coupon_applied"] == {"coupon_code": "FAKEWELCOME", "coupon_discount": 60}
    with pytest.raises(ToolFailureError, match="Invalid coupon"):
        s("apply_food_coupon", couponCode="NOPE", addressId=CAMPUS)
    with pytest.raises(ToolFailureError, match="minimum"):
        s("apply_food_coupon", couponCode="FAKEBIG", addressId=CAMPUS)
    s("flush_food_cart")
    with pytest.raises(ToolFailureError, match="empty"):
        s("apply_food_coupon", couponCode="FAKEWELCOME", addressId=CAMPUS)


def test_payment_options_shapes() -> None:
    s = Session()
    no_cart = s("get_payment_options", addressId=CAMPUS)
    assert no_cart == {
        "allMethods": [],
        "agenticPaymentEligible": False,
        "paymentAmount": None,
        "placeOrderToolName": "place_food_order",
    }
    fill_cart(s)
    out = s("get_payment_options", addressId=CAMPUS)
    assert out["agenticPaymentEligible"] is True
    assert out["platforms"]["mobile"]["methods"][0]["id"] == "fixture_upi_app_a"
    assert out["platforms"]["desktop"]["methods"][0]["id"] == "PayWithQR"
    assert out["cod"]["paymentMethod"] == "Cash"
    none = s("get_payment_options", ("upi_unavailable",), addressId=CAMPUS)
    assert "platforms" not in none
    assert none["agenticPaymentEligible"] is False


# ---------------------------------------------------------------------------------- placement
def test_cod_order_then_tracking_progresses() -> None:
    s = Session()
    fill_cart(s)
    placed = s("place_food_order", addressId=CAMPUS, paymentMethod="Cash")
    assert placed["status"] == "PLACED"
    order_id = placed["orderId"]
    assert s("get_food_cart", addressId=CAMPUS)["items"] == []
    active = s("get_food_orders", addressId=CAMPUS, activeOnly=True)["orders"]
    assert [o["orderId"] for o in active] == [order_id]
    seen = []
    for _ in range(7):  # FAKE_TRACK_STEP_SECONDS (default 15) per step
        seen.append(s("track_food_order", orderId=order_id)["orders"][0]["orderStatus"])
        s.now += 15
    assert seen == [
        "PLACED",
        "CONFIRMED",
        "PREPARING",
        "PICKED_UP",
        "ARRIVING",
        "DELIVERED",
        "DELIVERED",
    ]
    assert s("get_food_orders", addressId=CAMPUS, activeOnly=True)["orders"] == []
    assert len(s("get_food_orders", addressId=CAMPUS, orderCount=1)["orders"]) == 1
    details = s("get_food_order_details", orderId=order_id)
    assert details["items"][0]["quantity"] == 2
    assert s("track_food_order")["orders"] == []
    with pytest.raises(ToolFailureError, match="orderId"):
        s("track_food_order", orderId="nope")


@pytest.mark.parametrize(
    ("args", "scenarios", "message"),
    [
        ({}, (), "paymentMethod"),
        ({"paymentMethod": "UPI"}, (), "intentApp"),
        ({"paymentMethod": "UPI", "intentApp": "fixture_upi_app_a"}, ("upi_unavailable",), "UPI"),
        ({"paymentMethod": "Cash"}, ("cart_changed",), "cart has changed"),
        ({"paymentMethod": "Cash"}, ("closed_restaurant",), "closed"),
        ({"paymentMethod": "Cash"}, ("item_out_of_stock",), "out of stock"),
    ],
)
def test_place_rejections(args: dict[str, Any], scenarios: tuple[str, ...], message: str) -> None:
    s = Session()
    fill_cart(s, items=[{"menu_item_id": "item-fx-veg-biryani", "quantity": 1}])
    with pytest.raises(ToolFailureError, match=message):
        s("place_food_order", scenarios, addressId=CAMPUS, **args)
    assert s("get_food_orders", addressId=CAMPUS)["orders"] == []


def test_place_needs_cart_and_cod_valid_coupon() -> None:
    s = Session()
    with pytest.raises(ToolFailureError, match="empty"):
        s("place_food_order", addressId=CAMPUS, paymentMethod="Cash")
    fill_cart(s)
    s("apply_food_coupon", couponCode="FAKEUPI50", addressId=CAMPUS)
    with pytest.raises(ToolFailureError, match="online payment"):
        s("place_food_order", addressId=CAMPUS, paymentMethod="Cash")


def test_cart_changed_bumps_prices() -> None:
    s = Session()
    before = fill_cart(s)["pricing"]["to_pay"]
    after = s("get_food_cart", ("cart_changed",), addressId=CAMPUS)["pricing"]["to_pay"]
    assert after > before


def upi_order(s: Session, scenarios: tuple[str, ...] = ()) -> dict[str, Any]:
    fill_cart(s)
    return s(
        "place_food_order",
        scenarios,
        addressId=CAMPUS,
        paymentMethod="UPI",
        intentApp="fixture_upi_app_a",
    )


def echo(placed: dict[str, Any]) -> dict[str, Any]:
    keys = ("paasId", "orderId", "addressId", "cartId", "lat", "lng")
    return {k: placed[k] for k in keys}


def test_upi_pending_then_success_after_polls() -> None:
    s = Session()
    placed = upi_order(s)
    assert placed["status"] == "PENDING_PAYMENT"
    assert {"paasId", "orderId", "cartId", "lat", "lng"} <= set(placed)
    track = s("track_food_order", orderId=placed["orderId"])["orders"][0]
    assert track["orderStatus"] == "PENDING_PAYMENT"
    statuses = [s("check_payment_status", **echo(placed))["status"] for _ in range(3)]
    assert statuses == ["PENDING", "PENDING", "SUCCESS"]
    done = s("check_payment_status", **echo(placed))
    assert done["confirmed"] is True
    assert "requiresConfirmation" not in done
    again = s("confirm_order", orderId=placed["orderId"], addressId=CAMPUS)
    assert again["alreadyConfirmed"] is True
    order = s("get_food_orders", addressId=CAMPUS)["orders"][0]
    assert order["status"] == "PLACED"


@pytest.mark.parametrize(
    ("scenario", "status", "order_status"),
    [
        ("upi_failed", "FAILED", "PAYMENT_FAILED"),
        ("upi_refund_initiated", "REFUND-INITIATED", "CANCELLED"),
    ],
)
def test_upi_terminal_failures(scenario: str, status: str, order_status: str) -> None:
    s = Session()
    placed = upi_order(s, (scenario,))
    assert s("check_payment_status", **echo(placed))["status"] == status
    assert s("get_food_orders", addressId=CAMPUS)["orders"][0]["status"] == order_status
    with pytest.raises(ToolFailureError, match="cannot be confirmed"):
        s("confirm_order", orderId=placed["orderId"])


def test_failure_scenario_at_poll_time() -> None:
    s = Session()
    placed = upi_order(s)
    out = s("check_payment_status", ("upi_failed",), paasId=placed["paasId"])
    assert out["status"] == "FAILED"


def test_stuck_pending_and_confirm_at_cap() -> None:
    s = Session()
    placed = upi_order(s, ("upi_pending_forever",))
    for _ in range(5):
        assert s("check_payment_status", **echo(placed))["status"] == "PENDING"
    assert s("confirm_order", orderId=placed["orderId"])["status"] == "PENDING"


def test_pending_then_confirm_settles() -> None:
    s = Session()
    placed = upi_order(s)
    out = s("confirm_order", orderId=placed["orderId"], cartId=placed["cartId"])
    assert out["status"] == "CONFIRMED"
    assert out["alreadyConfirmed"] is False


def test_needs_confirm_flag() -> None:
    s = Session()
    s.world = World()
    placed = upi_order(s, ("upi_requires_confirmation",))
    out = {}
    for _ in range(3):
        out = s("check_payment_status", **echo(placed))
    assert out == {
        "status": "SUCCESS",
        "paasId": placed["paasId"],
        "orderId": placed["orderId"],
        "confirmed": False,
        "requiresConfirmation": True,
    }
    assert s("confirm_order", orderId=placed["orderId"])["confirmed"] is True


def test_payment_echo_mismatch_and_unknown() -> None:
    s = Session()
    placed = upi_order(s)
    with pytest.raises(ToolFailureError, match="paasId"):
        s("check_payment_status", paasId="nope")
    with pytest.raises(ToolFailureError, match="orderId does not match"):
        s("check_payment_status", paasId=placed["paasId"], orderId="other")
    with pytest.raises(ToolFailureError, match="cartId"):
        s("check_payment_status", paasId=placed["paasId"], cartId="other")
    with pytest.raises(ToolFailureError, match="orderId"):
        s("confirm_order", orderId="nope")
    with pytest.raises(ToolFailureError, match="paasId"):
        s.on("dineout")("check_payment_status", paasId=placed["paasId"])


# ---------------------------------------------------------------------------------- Dineout
LAT, LNG = 19.1072, 72.8371


def slots(s: Session, rest: str) -> list[dict[str, Any]]:
    out = s(
        "get_available_slots", restaurantId=rest, date="2026-12-20", latitude=LAT, longitude=LNG
    )
    assert "slots" not in out  # live: the text JSON only carries a message
    assert out["message"].startswith("Found")
    return list(out["_structured_content"]["slots"])


def booking_args(slot: dict[str, Any], deal: dict[str, Any], rest: str) -> dict[str, Any]:
    return {
        "restaurantId": rest,
        "slotId": deal["slotId"],
        "itemId": deal["itemId"],
        "reservationTime": slot["reservationTime"],
        "guestCount": 2,
        "latitude": LAT,
        "longitude": LNG,
    }


def test_dineout_search_details_and_slots() -> None:
    s = Session("dineout")
    found = s("search_restaurants_dineout", query="cafe", latitude=LAT, longitude=LNG, limit=1)
    assert found["restaurants"][0]["id"] == "do-fx-terrace"
    assert found["nextOffset"] is None
    everything = s("search_restaurants_dineout", query="zzz", latitude=LAT, longitude=LNG, limit=1)
    assert everything["nextOffset"] == 1
    details = s("get_restaurant_details", restaurantId="do-fx-rooftop", latitude=LAT, longitude=LNG)
    assert details["costForTwo"] == "₹1600 for two"
    assert details["rating"]["value"] == "4.2"
    assert details["distance"] == "2.4 km"
    rows = slots(s, "do-fx-terrace")
    assert len({r["dateStr"] for r in rows}) == 7
    deals = rows[0]["deals"]
    assert {d["isFree"] for d in deals} == {True, False}
    assert rows[0]["displayTime"] == "12:30 PM"
    with pytest.raises(ToolFailureError, match="date"):
        s(
            "get_available_slots",
            restaurantId="do-fx-terrace",
            date="20/12/2026",
            latitude=LAT,
            longitude=LNG,
        )
    with pytest.raises(ToolFailureError, match="restaurantId"):
        s("get_restaurant_details", restaurantId="nope", latitude=LAT, longitude=LNG)


def test_dineout_free_booking() -> None:
    s = Session("dineout")
    slot = slots(s, "do-fx-bistro")[2]
    args = booking_args(slot, slot["deals"][0], "do-fx-bistro")
    booked = s("book_table", **args)
    assert booked["status"] == "CONFIRMED"
    assert s("get_booking_status", orderId=booked["orderId"])["status"] == "confirmed"
    with pytest.raises(ToolFailureError, match="without payment"):
        s("book_table", **args, paymentMethod="UPI")
    with pytest.raises(ToolFailureError, match="slot"):
        s("book_table", **{**args, "slotId": 1})


def test_dineout_paid_upi_booking() -> None:
    s = Session("dineout")
    slot = slots(s, "do-fx-rooftop")[3]
    deal = slot["deals"][0]
    args = booking_args(slot, deal, "do-fx-rooftop")
    with pytest.raises(ToolFailureError, match="online payment"):
        s("book_table", **args)
    with pytest.raises(ToolFailureError, match="cartKey"):
        s("book_table", **args, paymentMethod="UPI", cartKey="nope", generateUPIQR=True)
    cart = s("create_cart", cartType="DEAL_TICKET_PURCHASE", **args)
    assert cart["amount"] == 500.0
    options = s("get_payment_options")
    assert "cod" not in options
    booked = s(
        "book_table", **args, paymentMethod="UPI", cartKey=cart["cartKey"], generateUPIQR=True
    )
    assert booked["status"] == "PENDING_PAYMENT"
    assert s("get_booking_status", orderId=booked["orderId"])["status"] == "pending_payment"
    for _ in range(3):
        last = s("check_payment_status", paasId=booked["paasId"], orderId=booked["orderId"])
    assert last["status"] == "SUCCESS"
    assert s("get_booking_status", orderId=booked["orderId"])["status"] == "confirmed"
    with pytest.raises(ToolFailureError, match="orderId"):
        s("get_booking_status", orderId="nope")


def test_dineout_create_cart_rejections() -> None:
    s = Session("dineout")
    base: dict[str, Any] = {"restaurantId": "do-fx-rooftop", "latitude": LAT, "longitude": LNG}
    with pytest.raises(ToolFailureError, match="Bill payment"):
        s("create_cart", cartType="DINEOUT", **base)
    with pytest.raises(ToolFailureError, match="Missing"):
        s("create_cart", cartType="DEAL_TICKET_PURCHASE", **base)


# ---------------------------------------------------------------------------------- Scenes
def test_scenes_discovery() -> None:
    s = Session("scenes")
    found = s("discover_events", latitude=LAT, longitude=LNG)
    assert {c["id"] for c in found["collectionChips"]} >= {"genre-fx-music", "genre-fx-free"}
    free = s("get_events_collection", collectionIdentifier="genre-fx-free")
    assert [e["eventId"] for e in free["events"]] == ["ev-fx-openmic"]
    with pytest.raises(ToolFailureError, match="collection"):
        s("get_events_collection", collectionIdentifier="nope")
    assert len(s("search_events", query="")["suggestions"]) <= 4
    assert s("search_events", query="indie")["suggestions"][0]["eventId"] == "ev-fx-indie"
    details = s("get_event_details", eventId="ev-fx-indie")
    assert details["venueId"] == "ven-fx-hall"
    assert details["price"] == "Starts at ₹299"
    assert details["eventName"] == "Fixture Indie Night"
    with pytest.raises(ToolFailureError, match="eventId"):
        s("get_event_details", eventId="nope")
    none = s("list_event_shows", eventId="ev-fx-indie", venueId="other")
    assert none["eventShowListing"]["dateGroupedEventShow"] == []


def first_show(s: Session, event_id: str) -> dict[str, Any]:
    listing = s("list_event_shows", eventId=event_id)["eventShowListing"]
    show = listing["dateGroupedEventShow"][0]["eventShow"][0]
    assert isinstance(show["id"], str)
    assert isinstance(show["show_time_unix"], int)
    assert "PM" in show["show_time_ist"]
    assert show["tickets"][0]["price"]["price"]["currencyCode"] == "INR"
    assert isinstance(show["tickets"][0]["price"]["price"]["units"], str)
    assert show["tickets"][0]["tnc"].startswith("<p>")
    return dict(show)


def cart_args(show: dict[str, Any], ticket: str) -> dict[str, Any]:
    return {
        "venueId": show["venue"]["venueId"],
        "showId": int(show["id"]),
        "ticketId": ticket,
        "showTime": show["show_time_unix"],
        "guestCount": 2,
        "latitude": LAT,
        "longitude": LNG,
    }


def test_scenes_free_upi_and_unavailable() -> None:
    s = Session("scenes")
    free_show = first_show(s, "ev-fx-openmic")
    free_args = cart_args(free_show, "tkt-fx-free")
    free = s("create_event_cart", **free_args)
    assert free["checkoutMode"] == "FREE"
    with pytest.raises(ToolFailureError, match="mismatched"):
        s("place_event_order", cartKey=free["cartKey"], paymentMethod="FREE")
    with pytest.raises(ToolFailureError, match="must be FREE"):
        s("place_event_order", cartKey=free["cartKey"], paymentMethod="UPI")
    done = s("place_event_order", cartKey=free["cartKey"], paymentMethod="FREE", **free_args)
    assert s("get_event_booking_status", orderId=done["orderId"])["status"] == "confirmed"

    show = first_show(s, "ev-fx-indie")
    sold_out = s("create_event_cart", **cart_args(show, "tkt-fx-vip"))
    assert sold_out["checkoutMode"] == "UNAVAILABLE"
    with pytest.raises(ToolFailureError, match="not available"):
        s("place_event_order", cartKey=sold_out["cartKey"], paymentMethod="UPI")

    paid = s("create_event_cart", **cart_args(show, "tkt-fx-ga"))
    assert paid["checkoutMode"] == "UPI"
    assert paid["totalAmount"] == {"currencyCode": "INR", "units": "598", "nanos": 0}
    options = s("get_payment_options", cartKey=paid["cartKey"])
    assert "cod" not in options
    placed = s(
        "place_event_order",
        ("upi_failed",),
        cartKey=paid["cartKey"],
        paymentMethod="UPI",
        generateUPIQR=True,
    )
    assert placed["isQrFlow"] is True
    assert placed["upiIntentUrl"].startswith("upi://")
    assert s("check_payment_status", paasId=placed["paasId"])["status"] == "FAILED"
    assert s("get_event_booking_status", orderId=placed["orderId"])["status"] == "failed"
    with pytest.raises(ToolFailureError, match="cartKey"):
        s("get_payment_options", cartKey=paid["cartKey"])  # consumed by the order
    with pytest.raises(ToolFailureError, match="cartKey"):
        s("place_event_order", cartKey="nope", paymentMethod="UPI")
    with pytest.raises(ToolFailureError, match="orderId"):
        s("get_event_booking_status", orderId="nope")


def test_scenes_cart_rejections() -> None:
    s = Session("scenes")
    show = first_show(s, "ev-fx-indie")
    with pytest.raises(ToolFailureError, match="showTime"):
        s("create_event_cart", **{**cart_args(show, "tkt-fx-ga"), "showTime": 1})
    with pytest.raises(ToolFailureError, match="show or ticket"):
        s("create_event_cart", **cart_args(show, "nope"))


def test_variant_required_item_needs_a_variant() -> None:
    s = Session()
    with pytest.raises(ToolFailureError, match="variant"):
        fill_cart(s, items=[{"menu_item_id": "item-fx-chk-biryani", "quantity": 1}])
    out = s("search_restaurants", query="pizza")["restaurants"][0]
    assert (out["availabilityStatus"], out["distanceKm"]) == ("OPEN", 6.8)


def test_place_rejected_min_order_and_cart_changed_payment() -> None:
    s = Session()
    fill_cart(s)
    with pytest.raises(ToolFailureError, match="Minimum order") as info:
        s("place_food_order", ("place_rejected_min_order",), addressId=CAMPUS, paymentMethod="Cash")
    assert info.value.report_id == "FAKE-REPORT-MINORDER"
    placed = upi_order(s)
    assert s("check_payment_status", ("cart_changed",), **echo(placed))["status"] == "CART_CHANGED"
    with pytest.raises(ToolFailureError, match="cannot be confirmed"):
        s("confirm_order", orderId=placed["orderId"])


def test_upi_paid_order_tracks_from_payment_time() -> None:
    s = Session()
    placed = upi_order(s)
    s.now += 100
    for _ in range(3):
        s("check_payment_status", **echo(placed))
    first = s("track_food_order", orderId=placed["orderId"])["orders"][0]
    assert first["orderStatus"] == "PLACED"
    assert first["trackUrl"].endswith(f"/_fake/track/{placed['orderId']}")
    assert placed["bridgeUrl"].startswith("http://localhost:8765/_fake/pay/")


def test_coupon_with_unknown_cod_validity() -> None:
    s = Session()
    fill_cart(s)
    coupons = s("fetch_food_coupons", restaurantId=BIRYANI, addressId=CAMPUS)
    mystery = next(c for c in coupons["moreOffers"] if c["couponCode"] == "FAKEMYSTERY")
    assert "codApplicable" not in mystery


def test_dineout_booking_with_order_id_only() -> None:
    s = Session("dineout")
    slot = slots(s, "do-fx-bistro")[0]
    args = booking_args(slot, slot["deals"][0], "do-fx-bistro")
    out = s("book_table", ("book_timeout_with_order_id",), **args)
    assert out["status"] == "PROCESSING"
    assert s("get_booking_status", orderId=out["orderId"])["status"] == "confirmed"


def test_unknown_tool_has_no_behaviour() -> None:
    ctx = CallContext("im", World(), frozenset(), NOW)
    assert dispatch("get_cart", {}, ctx) is None


def test_default_variations_and_min_addons() -> None:
    s = Session()
    chaas = fill_cart(s, rest=THALI, items=[{"menu_item_id": "item-fx-chaas", "quantity": 1}])
    assert chaas["items"][0]["subtotal"] == 39.0  # default variation, additive ₹0
    with pytest.raises(ToolFailureError, match="addon"):
        fill_cart(
            s, rest="rest-fx-sandwich", items=[{"menu_item_id": "item-fx-grill", "quantity": 1}]
        )
    grill = fill_cart(
        s,
        rest="rest-fx-sandwich",
        items=[
            {
                "menu_item_id": "item-fx-grill",
                "quantity": 1,
                "addons": [{"group_id": "grp-extra", "choice_id": "choice-cheese"}],
            }
        ],
    )
    assert grill["items"][0]["subtotal"] == 119 + 25
