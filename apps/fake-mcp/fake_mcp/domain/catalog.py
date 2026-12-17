"""Fictional, scrubbed catalog for the fake servers. No real restaurants, people or phone numbers.

Money is in rupees (as Swiggy returns it); the API converts to paise at its boundary.
Coordinates are a generic point near the campus; addresses are invented.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CAMPUS_LAT = 19.1072
CAMPUS_LNG = 72.8371

ADDRESSES: tuple[dict[str, Any], ...] = (
    {
        "id": "addr-fixture-home",
        "annotation": "HOME",
        "addressLine": "Fixture Apartments, Sample Nagar",
        "area": "Sample Nagar",
        "city": "Mumbai",
        "lat": 19.1201,
        "lng": 72.8512,
    },
    {
        "id": "addr-fixture-campus-gate1",
        "annotation": "WORK",
        "addressLine": "Near Gate 1, Fixture College Road",
        "area": "Vile Parle West",
        "city": "Mumbai",
        "lat": CAMPUS_LAT,
        "lng": CAMPUS_LNG,
    },
)
DEFAULT_ADDRESS_ID = "addr-fixture-home"


@dataclass(frozen=True)
class Variation:
    variation_id: str
    name: str
    price: float  # additive (priceModel "additive"); 0 is sent as an absent `price`
    in_stock: bool = True


@dataclass(frozen=True)
class VariantGroup:
    group_id: str
    name: str
    variations: tuple[Variation, ...]
    default: str | None = None  # the variation flagged `default: 1`; None = must choose


@dataclass(frozen=True)
class Addon:
    choice_id: str
    group_id: str
    name: str
    price: float


@dataclass(frozen=True)
class MenuItem:
    id: str
    name: str
    price: float
    is_veg: bool
    category: str
    subcategory: str | None = None
    variations: tuple[VariantGroup, ...] = ()  # legacy "variations"
    variants_v2: tuple[VariantGroup, ...] = ()
    addons: tuple[Addon, ...] = ()
    oos_candidate: bool = False  # goes out of stock under the item_out_of_stock scenario
    in_stock: bool = True
    min_addons: int = 0
    rating: str = "4.4"


@dataclass(frozen=True)
class Restaurant:
    id: str
    name: str
    cuisines: tuple[str, ...]
    rating: float
    eta_min: int
    distance_km: float
    availability: str  # OPEN / CLOSED / UNAVAILABLE
    pure_veg: bool
    cost_for_two: int
    items: tuple[MenuItem, ...] = field(default_factory=tuple)


_SIZE = VariantGroup(
    "grp-size",
    "Size",
    (Variation("var-regular", "Regular", 0.0), Variation("var-large", "Large", 60.0)),
    default="var-regular",
)
_PORTION = VariantGroup(  # no default: the item must be customised (disabled in the app)
    "grp-portion",
    "Portion",
    (Variation("var-half", "Half", 0.0), Variation("var-full", "Full", 90.0)),
)
_SPICE = VariantGroup(
    "grp-spice",
    "Spice level",
    (Variation("var-mild", "Mild", 0.0), Variation("var-hot", "Hot", 0.0, in_stock=False)),
    default="var-mild",
)
_RAITA = Addon("choice-raita", "grp-sides", "Fixture Raita", 30.0)
_CHEESE = Addon("choice-cheese", "grp-extra", "Extra cheese", 25.0)

RESTAURANTS: tuple[Restaurant, ...] = (
    Restaurant(
        "rest-fx-biryani",
        "Fixture Biryani House",
        ("Biryani", "North Indian"),
        4.3,
        28,
        1.2,
        "OPEN",
        False,
        400,
        (
            MenuItem(
                "item-fx-chk-biryani",
                "Fixture Chicken Biryani",
                249.0,
                False,
                "Biryani",
                variations=(_PORTION,),  # no default variation: needs customisation
                addons=(_RAITA,),
            ),
            MenuItem(
                "item-fx-veg-biryani",
                "Fixture Veg Biryani",
                199.0,
                True,
                "Biryani",
                addons=(_RAITA,),
                oos_candidate=True,
            ),
            MenuItem(
                "item-fx-paneer-tikka",
                "Sample Paneer Tikka",
                219.0,
                True,
                "Starters",
                subcategory="Tandoor",
            ),
            MenuItem("item-fx-gulab", "Mock Gulab Jamun (2 pcs)", 79.0, True, "Desserts"),
            MenuItem(
                "item-fx-kebab",
                "Fixture Seekh Kebab",
                259.0,
                False,
                "Starters",
                subcategory="Tandoor",
                in_stock=False,
            ),
        ),
    ),
    Restaurant(
        "rest-fx-thali",
        "Placeholder Pure Veg Thali",
        ("Thali", "Gujarati"),
        4.5,
        22,
        0.8,
        "OPEN",
        True,
        300,
        (
            MenuItem(
                "item-fx-mini-thali",
                "Placeholder Mini Thali",
                149.0,
                True,
                "Thalis",
                oos_candidate=True,
            ),
            MenuItem("item-fx-jain-thali", "Placeholder Jain Thali", 179.0, True, "Thalis"),
            MenuItem(
                "item-fx-chaas", "Sample Masala Chaas", 39.0, True, "Drinks", variations=(_SPICE,)
            ),
        ),
    ),
    Restaurant(
        "rest-fx-sandwich",
        "Sample Sandwich Corner",
        ("Sandwiches", "Fast Food"),
        4.1,
        18,
        0.4,
        "OPEN",
        True,
        200,
        (
            MenuItem(
                "item-fx-grill",
                "Sample Grilled Sandwich",
                119.0,
                True,
                "Sandwiches",
                variations=(_SIZE,),
                addons=(_CHEESE,),
                min_addons=1,  # needs an addon: disabled in the app
            ),
            MenuItem("item-fx-cold-coffee", "Sample Cold Coffee", 89.0, True, "Drinks"),
        ),
    ),
    Restaurant(
        "rest-fx-momo",
        "Mock Momo Bar",
        ("Momos", "Chinese"),
        4.0,
        35,
        2.1,
        "CLOSED",
        False,
        350,
        (MenuItem("item-fx-momo", "Mock Chicken Momos", 159.0, False, "Momos"),),
    ),
    Restaurant(
        "rest-fx-dosa",
        "Dummy Dosa Point",
        ("South Indian",),
        3.9,
        45,
        5.5,
        "UNAVAILABLE",
        True,
        250,
        (MenuItem("item-fx-dosa", "Dummy Masala Dosa", 99.0, True, "Dosas"),),
    ),
    Restaurant(  # OPEN but outside the 3 km campus radius
        "rest-fx-pizza",
        "Sample Pizza Studio",
        ("Pizza", "Italian"),
        4.2,
        40,
        6.8,
        "OPEN",
        False,
        600,
        (MenuItem("item-fx-margherita", "Sample Margherita", 299.0, True, "Pizza"),),
    ),
)

COUPONS: tuple[dict[str, Any], ...] = (
    {
        "code": "FAKEWELCOME",
        "title": "20% off up to Rs 60",
        "percent": 20,
        "cap": 60.0,
        "min_cart": 149.0,
        "cod": True,
        "kind": "best",
    },
    {
        "code": "FAKEUPI50",
        "title": "Rs 50 off on UPI",
        "flat": 50.0,
        "min_cart": 199.0,
        "cod": False,
        "kind": "payment",
    },
    {
        "code": "FAKEBIG",
        "title": "Rs 150 off above Rs 999",
        "flat": 150.0,
        "min_cart": 999.0,
        "cod": True,
        "kind": "more",
    },
    {  # COD validity not stated: hidden under COD by the app
        "code": "FAKEMYSTERY",
        "title": "Rs 20 off",
        "flat": 20.0,
        "min_cart": 99.0,
        "kind": "more",
    },
)
SUGGESTED_COUPON = "FAKEWELCOME"

DELIVERY_FEE = 25.0
PLATFORM_FEE = 10.0
PACKAGING_FEE = 15.0
TAX_RATE = 0.05

UPI_MOBILE_METHODS: tuple[dict[str, str], ...] = (
    {"id": "fixture_upi_app_a", "name": "Fixture UPI App A"},
    {"id": "fixture_upi_app_b", "name": "Fixture UPI App B"},
)
UPI_DESKTOP_METHODS: tuple[dict[str, str], ...] = ({"id": "PayWithQR", "name": "Scan QR"},)

TRACK_STEPS: tuple[tuple[str, str], ...] = (
    ("PLACED", "Arriving in 30 mins"),
    ("CONFIRMED", "Arriving in 27 mins"),
    ("PREPARING", "Arriving in 22 mins"),
    ("PICKED_UP", "Arriving in 12 mins"),
    ("ARRIVING", "Arriving in 3 mins"),
    ("DELIVERED", "Delivered"),
)

# ---------------------------------------------------------------------------------- Dineout
DINEOUT_RESTAURANTS: tuple[dict[str, Any], ...] = (
    {
        "id": "do-fx-terrace",
        "name": "Fixture Terrace Cafe",
        "cuisines": ["Cafe", "Continental"],
        "rating": 4.4,
        "costForTwo": 900,
        "distanceKm": 1.1,
        "locality": "Sample Nagar",
        "free": True,
        "paid_price": 100.0,
    },
    {
        "id": "do-fx-rooftop",
        "name": "Sample Rooftop Grill",
        "cuisines": ["Grill", "North Indian"],
        "rating": 4.2,
        "costForTwo": 1600,
        "distanceKm": 2.4,
        "locality": "Fixture Heights",
        "free": False,
        "paid_price": 250.0,
    },
    {
        "id": "do-fx-bistro",
        "name": "Mock Bistro",
        "cuisines": ["Italian"],
        "rating": 4.0,
        "costForTwo": 1200,
        "distanceKm": 3.0,
        "locality": "Placeholder Park",
        "free": True,
        "paid_price": None,
    },
)
SLOT_TIMES: tuple[tuple[int, int, str], ...] = (
    (12, 30, "Lunch"),
    (13, 30, "Lunch"),
    (19, 30, "Dinner"),
    (21, 0, "Dinner"),
)

# ---------------------------------------------------------------------------------- Scenes
EVENT_CHIPS: tuple[dict[str, str], ...] = (
    {"id": "genre-fx-music", "label": "Music"},
    {"id": "genre-fx-comedy", "label": "Comedy"},
    {"id": "genre-fx-free", "label": "Free entry"},
)
EVENTS: tuple[dict[str, Any], ...] = (
    {
        "eventId": "ev-fx-indie",
        "title": "Fixture Indie Night",
        "genres": ["genre-fx-music"],
        "venueId": "ven-fx-hall",
        "venue": "Fixture Hall",
        "locality": "Sample Nagar",
        "tickets": [("tkt-fx-ga", "General", 299.0, True), ("tkt-fx-vip", "VIP", 799.0, False)],
    },
    {
        "eventId": "ev-fx-openmic",
        "title": "Sample Open Mic",
        "genres": ["genre-fx-comedy", "genre-fx-free"],
        "venueId": "ven-fx-cafe",
        "venue": "Sample Cafe Stage",
        "locality": "Placeholder Park",
        "tickets": [("tkt-fx-free", "Free pass", 0.0, True)],
    },
    {
        "eventId": "ev-fx-comedy",
        "title": "Mock Comedy Hour",
        "genres": ["genre-fx-comedy"],
        "venueId": "ven-fx-hall",
        "venue": "Fixture Hall",
        "locality": "Sample Nagar",
        "tickets": [("tkt-fx-std", "Standard", 499.0, True)],
    },
)


def restaurant(restaurant_id: str) -> Restaurant | None:
    return next((r for r in RESTAURANTS if r.id == restaurant_id), None)


def menu_item(restaurant_id: str, item_id: str) -> MenuItem | None:
    rest = restaurant(restaurant_id)
    if rest is None:
        return None
    return next((i for i in rest.items if i.id == item_id), None)


def dineout_restaurant(restaurant_id: str) -> dict[str, Any] | None:
    return next((r for r in DINEOUT_RESTAURANTS if r["id"] == restaurant_id), None)


def event(event_id: str) -> dict[str, Any] | None:
    return next((e for e in EVENTS if e["eventId"] == event_id), None)
