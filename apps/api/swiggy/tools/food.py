"""Typed async wrappers for the Swiggy Food server (`/food`).

Input schemas follow docs/swiggy-live-tools-2026-12-16.md. Output field names are NOT in the live
contract: models accept the fake's names plus likely alternatives and keep unknown keys
(`extra="allow"`); amounts are converted to integer paise. Re-check against the human-run live COD
order (M1 lane F).

Retry classes (ADR 0006/0016): every read, `update_food_cart`, `flush_food_cart`,
`apply_food_coupon`, `check_payment_status` and `confirm_order` are "safe"; `place_food_order` is
"never" (use swiggy.services.placement for check-then-retry).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import AliasChoices, Field

from swiggy.tools import ToolModel, parse, tool
from swiggy.tools.money import OptionalPaise, Paise, to_paise
from swiggy.tools.payments import (
    ConfirmResult,
    PaymentHandles,
    PaymentState,
    PaymentStatus,
    check_payment_status,
    confirm_order,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from swiggy.client import SwiggyMcp

SERVER = "food"

GET_ADDRESSES = tool(SERVER, "get_addresses", "safe")
SEARCH_RESTAURANTS = tool(SERVER, "search_restaurants", "safe")
GET_RESTAURANT_MENU = tool(SERVER, "get_restaurant_menu", "safe")
SEARCH_MENU = tool(SERVER, "search_menu", "safe")
UPDATE_FOOD_CART = tool(SERVER, "update_food_cart", "safe")
GET_FOOD_CART = tool(SERVER, "get_food_cart", "safe")
FLUSH_FOOD_CART = tool(SERVER, "flush_food_cart", "safe")
FETCH_FOOD_COUPONS = tool(SERVER, "fetch_food_coupons", "safe")
APPLY_FOOD_COUPON = tool(SERVER, "apply_food_coupon", "safe")
GET_PAYMENT_OPTIONS = tool(SERVER, "get_payment_options", "safe")
PLACE_FOOD_ORDER = tool(SERVER, "place_food_order", "never")
GET_FOOD_ORDERS = tool(SERVER, "get_food_orders", "safe")
GET_FOOD_ORDER_DETAILS = tool(SERVER, "get_food_order_details", "safe")
TRACK_FOOD_ORDER = tool(SERVER, "track_food_order", "safe")

__all__ = [
    "ConfirmResult",
    "PaymentHandles",
    "PaymentState",
    "PaymentStatus",
    "check_payment_status",
    "confirm_order",
]

# Tools the M1 group-order flow cannot run without (checked up front with ensure_tools).
DROP_FLOW_TOOLS = (
    "get_addresses",
    "search_restaurants",
    "get_restaurant_menu",
    "flush_food_cart",
    "update_food_cart",
    "get_food_cart",
    "get_payment_options",
    "place_food_order",
    "check_payment_status",
    "confirm_order",
    "get_food_orders",
    "track_food_order",
)


def _f(*names: str, default: Any = None) -> Any:
    return Field(default=default, validation_alias=AliasChoices(*names))


# ---------------------------------------------------------------------------------- addresses
class Address(ToolModel):
    id: str = Field(validation_alias=AliasChoices("id", "addressId", "address_id"))
    label: str | None = _f("annotation", "label", "tag", "addressTag")
    address_line: str | None = _f("addressLine", "address", "fullAddress", "address_line")
    area: str | None = _f("area", "locality")
    city: str | None = _f("city")
    lat: float | None = _f("lat", "latitude")
    lng: float | None = _f("lng", "longitude")

    @property
    def summary(self) -> str:
        parts = [p for p in (self.address_line, self.area, self.city) if p]
        return ", ".join(parts)[:80]


class Pagination(ToolModel):
    page: int = 1
    page_size: int | None = _f("pageSize", "page_size")
    total: int | None = None
    total_pages: int | None = _f("totalPages", "total_pages")
    has_more: bool = _f("hasMore", "has_more", default=False)


class AddressResolution(ToolModel):
    resolution_source: str | None = _f("resolutionSource", "resolution_source")
    needs_user_clarification: bool | None = _f("needsUserClarification")
    candidate_address_ids: list[str] = _f("candidateAddressIds", default=[])
    default_address_id: str | None = _f("defaultAddressId", "default_address_id")


class AddressPage(ToolModel):
    """Live: `{addresses, total, pagination, resolution{resolutionSource, ...}}`; with no saved
    address there is no defaultAddressId and resolutionSource is "no_saved_address"."""

    addresses: list[Address] = Field(default_factory=list)
    total: int | None = None
    default_address_id_top: str | None = _f("defaultAddressId", "default_address_id")
    resolution_source_top: str | None = _f("resolutionSource")
    resolution: AddressResolution | None = None
    pagination: Pagination = Field(default_factory=Pagination)

    @property
    def default_address_id(self) -> str | None:
        if self.default_address_id_top:
            return self.default_address_id_top
        return self.resolution.default_address_id if self.resolution else None

    @property
    def resolution_source(self) -> str | None:
        if self.resolution and self.resolution.resolution_source:
            return self.resolution.resolution_source
        return self.resolution_source_top

    @property
    def no_saved_address(self) -> bool:
        return not self.addresses


# ---------------------------------------------------------------------------------- restaurants
class Restaurant(ToolModel):
    """Live: avgRating number, totalRatings and costForTwo display strings, deliveryTimeRange,
    distanceKm, availabilityStatus. There is no restaurant-level veg flag."""

    id: str = Field(validation_alias=AliasChoices("id", "restaurantId", "restaurant_id"))
    name: str
    cuisines: list[str] = _f("cuisines", "cuisine", default=[])
    rating: float | None = _f("avgRating", "rating", "avg_rating")
    total_ratings: str | None = _f("totalRatings")
    area_name: str | None = _f("areaName", "area")
    distance_km: float | None = _f("distanceKm", "distance_km")
    delivery_time_minutes: int | None = _f("deliveryTimeMinutes")
    delivery_time_range: str | None = _f("deliveryTimeRange")
    sla: dict[str, Any] | None = None
    availability_status: str = _f("availabilityStatus", "availability_status", default="UNKNOWN")
    cost_for_two: Any = _f("costForTwo", "cost_for_two")
    # Live `get_restaurant_menu` sends a boolean `isOpen` and no `availabilityStatus`.
    open_flag: bool | None = _f("isOpen", "is_open")

    @property
    def is_open(self) -> bool:
        if self.open_flag is not None:
            return self.open_flag
        return self.availability_status.upper() == "OPEN"

    @property
    def eta_text(self) -> str | None:
        if self.delivery_time_range:
            return self.delivery_time_range
        if self.delivery_time_minutes is not None:
            return f"{self.delivery_time_minutes} mins"
        if not self.sla:
            return None
        text = self.sla.get("slaString")
        if isinstance(text, str):
            return text
        minutes = self.sla.get("deliveryTime")
        return f"{minutes} mins" if isinstance(minutes, int | float) else None

    @property
    def cost_for_two_text(self) -> str | None:
        """Display text as returned (live: "₹200 for two")."""
        if self.cost_for_two is None or isinstance(self.cost_for_two, bool):
            return None
        return str(self.cost_for_two)


class RestaurantSearch(ToolModel):
    restaurants: list[Restaurant] = Field(default_factory=list)
    has_more: bool = _f("hasMore", "has_more", default=False)
    next_offset: int | None = _f("nextOffset", "next_offset")
    available_filters: list[dict[str, Any]] = _f(
        "availableFilters", "available_filters", default=[]
    )
    sorts: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------------- menu
class VariationOption(ToolModel):
    """Legacy flat entry `{name, id, groupId, price?, isVeg, default?, inStock?}`. Prices are
    additive; a missing price adds ₹0. `inStock` is 1 or absent (absent = not available)."""

    id: str = Field(validation_alias=AliasChoices("id", "variation_id", "variationId"))
    name: str | None = None
    group_id: str = Field(validation_alias=AliasChoices("groupId", "group_id"))
    price_paise: OptionalPaise = _f("price", "price_paise")
    is_veg: bool | None = _f("isVeg", "is_veg")
    default: bool = False
    in_stock: bool = _f("inStock", "in_stock", default=False)


class AddonChoice(ToolModel):
    id: str = Field(validation_alias=AliasChoices("id", "choice_id", "choiceId"))
    name: str | None = None
    price_paise: OptionalPaise = _f("price", "price_paise")


class AddonGroup(ToolModel):
    group_id: str = Field(validation_alias=AliasChoices("groupId", "group_id"))
    group_name: str | None = _f("groupName", "group_name")
    choices: list[AddonChoice] = Field(default_factory=list)
    max_addons: int | None = _f("maxAddons")
    max_free_addons: int | None = _f("maxFreeAddons")
    min_addons: int = _f("minAddons", "min_addons", default=0)


class MenuItem(ToolModel):
    """Live `search_menu` item. `inStock` is 1 or absent; absent means not orderable."""

    id: str = Field(validation_alias=AliasChoices("menu_item_id", "id", "itemId", "menuItemId"))
    name: str
    price_paise: Paise = Field(validation_alias=AliasChoices("price", "finalPrice", "price_paise"))
    is_veg: bool | None = _f("isVeg", "is_veg", "veg")
    in_stock: bool = _f("inStock", "in_stock", default=False)
    has_variants: bool | None = _f("hasVariants")
    has_addons: bool | None = _f("hasAddons")
    price_model: str | None = _f("priceModel")
    rating: str | None = None
    variations: list[VariationOption] = Field(default_factory=list)
    variants_v2: list[dict[str, Any]] = _f("variantsV2", "variants_v2", default=[])
    addons: list[AddonGroup] = Field(default_factory=list)
    restaurant_id: str | None = _f("restaurant_id", "restaurantId")
    restaurant_name: str | None = _f("restaurant_name", "restaurantName")

    def default_variants(self) -> tuple[tuple[str, str], ...] | None:
        """(group_id, variation_id) of the in-stock `default: 1` choice of every variation
        group, or None if some group has none (the item then needs customisation)."""
        groups: dict[str, list[VariationOption]] = {}
        for option in self.variations:
            groups.setdefault(option.group_id, []).append(option)
        chosen: list[tuple[str, str]] = []
        for group_id, options in groups.items():
            pick = next((o for o in options if o.default and o.in_stock), None)
            if pick is None:
                return None
            chosen.append((group_id, pick.id))
        return tuple(chosen)

    @property
    def orderable(self) -> bool:
        """Live finding 2: in stock, every variation group has an in-stock default, no
        variantsV2 (not seen live) and no group that needs addons (minAddons > 0)."""
        return (
            self.in_stock
            and not self.variants_v2
            and all(group.min_addons == 0 for group in self.addons)
            and self.default_variants() is not None
        )

    @property
    def default_price_paise(self) -> int:
        """Item price plus the additive price of each default variation."""
        defaults = dict(self.default_variants() or ())
        extra = sum(o.price_paise or 0 for o in self.variations if defaults.get(o.group_id) == o.id)
        return self.price_paise + extra

    def default_line(self, quantity: int) -> CartLineIn:
        """The cart line for this item with its default variations (send these)."""
        return CartLineIn(self.id, quantity, variants=self.default_variants() or ())


class MenuCategory(ToolModel):
    # Live `get_restaurant_menu` names a category `title`; the fixtures and search_menu use `name`.
    name: str = Field(validation_alias=AliasChoices("name", "title"))
    items: list[MenuItem] = Field(default_factory=list)
    subcategories: list[MenuCategory] = Field(default_factory=list)

    def flat(self, prefix: str = "") -> Iterator[tuple[str, MenuItem]]:
        label = f"{prefix} · {self.name}" if prefix else self.name
        for item in self.items:
            yield label, item
        for sub in self.subcategories:
            yield from sub.flat(label)


class Menu(ToolModel):
    restaurant: Restaurant | None = None
    categories: list[MenuCategory] = Field(default_factory=list)
    page: int = 1
    page_size: int | None = _f("pageSize", "page_size")
    has_more: bool = _f("hasMore", "has_more", default=False)

    def flat_items(self) -> list[tuple[str, MenuItem]]:
        """(category label "Cat · Sub", item) for every item, subcategories flattened."""
        return [pair for cat in self.categories for pair in cat.flat()]


class MenuSearch(ToolModel):
    items: list[MenuItem] = Field(default_factory=list)
    next_offset: int | None = _f("nextOffset", "next_offset")


# ---------------------------------------------------------------------------------- cart
@dataclass(frozen=True)
class CartLineIn:
    """One `cartItems` entry. M1 sends only id + quantity (ADR 0015); keys are snake_case."""

    menu_item_id: str
    quantity: int
    variants: tuple[tuple[str, str], ...] = ()
    variants_v2: tuple[tuple[str, str], ...] = ()
    addons: tuple[tuple[str, str], ...] = field(default=())  # (group_id, choice_id)

    def to_arg(self) -> dict[str, Any]:
        out: dict[str, Any] = {"menu_item_id": self.menu_item_id, "quantity": self.quantity}
        if self.variants:
            out["variants"] = [{"group_id": g, "variation_id": v} for g, v in self.variants]
        if self.variants_v2:
            out["variantsV2"] = [{"group_id": g, "variation_id": v} for g, v in self.variants_v2]
        if self.addons:
            out["addons"] = [{"group_id": g, "choice_id": c} for g, c in self.addons]
        return out


class CartItem(ToolModel):
    menu_item_id: str = Field(
        validation_alias=AliasChoices("menu_item_id", "menuItemId", "itemId", "id")
    )
    name: str | None = None
    quantity: int
    is_veg: bool | None = _f("isVeg", "is_veg")
    in_stock: bool | None = _f("inStock", "in_stock")
    subtotal_paise: OptionalPaise = _f("subtotal", "subtotal_paise")
    final_price_paise: OptionalPaise = _f("final_price", "finalPrice", "final_price_paise")
    valid_addons: list[dict[str, Any]] = _f("valid_addons", "validAddons", default=[])


ItemTotalBasis = Literal["post_discount", "pre_discount", "unknown"]
_NOT_FEES = frozenset({"item_total", "item_total_strike_off", "to_pay", "coupon_discount"})


class Pricing(ToolModel):
    item_total_paise: OptionalPaise = _f("item_total", "itemTotal")
    item_total_strike_off: bool | None = _f("item_total_strike_off", "itemTotalStrikeOff")
    coupon_discount_paise: OptionalPaise = _f("coupon_discount", "couponDiscount")
    to_pay_paise: Paise = Field(validation_alias=AliasChoices("to_pay", "toPay"))

    @property
    def item_total_basis(self) -> ItemTotalBasis:
        """Live finding 6: true → post-discount, false → pre-discount, absent → unknown."""
        if self.item_total_strike_off is None:
            return "unknown"
        return "post_discount" if self.item_total_strike_off else "pre_discount"

    def fees_paise(self) -> dict[str, int]:
        """Every other numeric pricing field (delivery, platform, packaging, taxes, ...)."""
        out: dict[str, int] = {}
        for key, value in (self.model_extra or {}).items():
            if key in _NOT_FEES or isinstance(value, bool):
                continue
            if isinstance(value, int | float | str):
                try:
                    out[key] = to_paise(value)
                except Exception:  # noqa: S112 - non-numeric extras are not fees
                    continue
        return out


class CouponApplied(ToolModel):
    coupon_code: str | None = _f("coupon_code", "couponCode", "code")
    coupon_discount_paise: OptionalPaise = _f("coupon_discount", "couponDiscount")

    @property
    def state(self) -> Literal["applied", "suggested"]:
        """Live finding 6: discount 0 (or absent) means the coupon was only suggested."""
        return "applied" if (self.coupon_discount_paise or 0) > 0 else "suggested"


class Offers(ToolModel):
    coupon_applied: CouponApplied | None = _f("coupon_applied", "couponApplied")


class Cart(ToolModel):
    cart_id: str | None = _f("cartId", "cart_id")
    restaurant_id: str | None = _f("restaurantId", "restaurant_id")
    restaurant_name: str | None = _f("restaurantName", "restaurant_name")
    items: list[CartItem] = Field(default_factory=list)
    pricing: Pricing | None = None
    offers: Offers | None = None

    @property
    def is_empty(self) -> bool:
        return not self.items

    @property
    def to_pay_paise(self) -> int | None:
        """Show this, never a recomputed total."""
        return self.pricing.to_pay_paise if self.pricing else None

    @property
    def coupon(self) -> CouponApplied | None:
        return self.offers.coupon_applied if self.offers else None

    def quantities(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for item in self.items:
            out[item.menu_item_id] = out.get(item.menu_item_id, 0) + item.quantity
        return out


# ---------------------------------------------------------------------------------- coupons
class Coupon(ToolModel):
    coupon_code: str = Field(validation_alias=AliasChoices("couponCode", "coupon_code", "code"))
    title: str | None = _f("title", "description")
    applicable: bool | None = _f("applicable", "isApplicable")
    discount_paise: OptionalPaise = _f("discount", "discountAmount")
    cod_applicable: bool | None = _f("codApplicable", "isCodApplicable", "validForCod")


class CouponList(ToolModel):
    best_coupons: list[Coupon] = _f("bestCoupons", "best_coupons", default=[])
    more_offers: list[Coupon] = _f("moreOffers", "more_offers", default=[])
    payment_offers: list[Coupon] = _f("paymentOffers", "payment_offers", default=[])

    def all(self) -> list[Coupon]:
        return [*self.best_coupons, *self.more_offers, *self.payment_offers]

    def for_method(self, method: Literal["COD", "UPI"]) -> tuple[list[Coupon], int]:
        """(coupons to recommend, hidden_for_cod). Under COD only explicitly COD-valid coupons
        are shown; unknown validity is hidden (ADR 0015 §6)."""
        coupons = self.all()
        if method == "UPI":
            return coupons, 0
        shown = [c for c in coupons if c.cod_applicable is True]
        return shown, len(coupons) - len(shown)

    def best(self, method: Literal["COD", "UPI"]) -> Coupon | None:
        shown, _ = self.for_method(method)
        candidates = [c for c in shown if c.applicable is True]
        return max(candidates, key=lambda c: c.discount_paise or 0, default=None)


# ---------------------------------------------------------------------------------- payment
class PaymentMethodOption(ToolModel):
    id: str
    name: str | None = None


class PaymentOptions(ToolModel):
    """Live without a cart: `{allMethods: [], agenticPaymentEligible: false, paymentAmount: null,
    placeOrderToolName}`. `agenticPaymentEligible: false` means no UPI for this account."""

    platforms: dict[str, Any] | None = None
    cod: Any = None
    all_methods: list[dict[str, Any]] = _f("allMethods", "all_methods", default=[])
    agentic_payment_eligible: bool | None = _f("agenticPaymentEligible")
    payment_amount_paise: OptionalPaise = _f("paymentAmount")
    place_order_tool_name: str | None = _f("placeOrderToolName")

    def _methods(self, platform: str) -> list[PaymentMethodOption]:
        block = (self.platforms or {}).get(platform)
        raw = block.get("methods") if isinstance(block, dict) else None
        return [PaymentMethodOption.model_validate(m) for m in raw or [] if isinstance(m, dict)]

    @property
    def upi_apps(self) -> list[PaymentMethodOption]:
        """Mobile intent apps; `id` is echoed byte-for-byte as intentApp (not used in M1)."""
        return self._methods("mobile")

    @property
    def upi_qr_available(self) -> bool:
        """ADR 0015 §7: UPI iff platforms.desktop.methods[] is non-empty (generateUPIQR path),
        and never when agenticPaymentEligible is false."""
        return self.agentic_payment_eligible is not False and bool(self._methods("desktop"))

    @property
    def cod_available(self) -> bool:
        if isinstance(self.cod, dict):
            return self.cod.get("available", True) is not False
        return bool(self.cod)


class PlaceResult(ToolModel):
    status: str = "UNKNOWN"
    order_id: str | None = _f("orderId", "order_id")
    paas_id: str | None = _f("paasId", "paas_id")
    cart_id: str | None = _f("cartId", "cart_id")
    address_id: str | None = _f("addressId", "address_id")
    lat: Any = None
    lng: Any = None
    to_pay_paise: OptionalPaise = _f("toPay", "to_pay")
    bridge_url: str | None = _f("bridgeUrl", "bridge_url")
    polling_interval_ms: int | None = _f("pollingIntervalInMs")
    max_poll_ms: int | None = _f("maxTimeToPollForInMs")

    @property
    def pending_payment(self) -> bool:
        """Never present PENDING_PAYMENT as placed (live finding 2)."""
        return self.status.upper() == "PENDING_PAYMENT" or (
            self.paas_id is not None and self.status.upper() not in {"PLACED", "CONFIRMED"}
        )

    @property
    def echo_lat(self) -> str | None:
        """lat exactly as returned (stored as text, echoed only if returned)."""
        return None if self.lat is None else str(self.lat)

    @property
    def echo_lng(self) -> str | None:
        return None if self.lng is None else str(self.lng)


# ---------------------------------------------------------------------------------- orders
class FoodOrder(ToolModel):
    order_id: str = Field(validation_alias=AliasChoices("orderId", "order_id", "id"))
    restaurant_id: str | None = _f("restaurantId", "restaurant_id")
    restaurant_name: str | None = _f("restaurantName", "restaurant_name")
    status: str | None = _f("status", "orderStatus")
    total_paise: OptionalPaise = _f("orderTotal", "totalAmount", "to_pay", "toPay")
    placed_at_raw: Any = _f("placedAt", "orderTime", "createdAt", "placed_at")
    is_active: bool | None = _f("isActive", "is_active")

    @property
    def placed_at(self) -> datetime | None:
        """Epoch seconds, epoch milliseconds or ISO-8601; None when absent or unparseable."""
        raw = self.placed_at_raw
        if isinstance(raw, bool) or raw is None:
            return None
        if isinstance(raw, int | float):
            seconds = raw / 1000 if raw > 1e11 else raw
            return datetime.fromtimestamp(seconds, tz=UTC)
        if isinstance(raw, str):
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                return None
            return parsed if parsed.tzinfo else None
        return None

    @property
    def looks_payment_pending(self) -> bool:
        return (self.status or "").upper() in {"PENDING_PAYMENT", "PAYMENT_PENDING"}


class FoodOrders(ToolModel):
    orders: list[FoodOrder] = Field(default_factory=list)


class FoodOrderDetails(FoodOrder):
    items: list[dict[str, Any]] = Field(default_factory=list)
    pricing: dict[str, Any] | None = None


class TrackedOrder(ToolModel):
    order_id: str | None = _f("orderId", "order_id")
    order_status: str | None = _f("orderStatus", "status")
    eta_text: str | None = _f("etaText", "eta_text", "eta")
    track_url: str | None = _f("trackUrl", "track_url")


class Tracking(ToolModel):
    orders: list[TrackedOrder] = Field(default_factory=list)
    status_message: str | None = _f("statusMessage")


# ---------------------------------------------------------------------------------- wrappers
async def get_addresses(
    mcp: SwiggyMcp,
    *,
    page: int = 1,
    page_size: int = 10,
    selected_address_id: str | None = None,
) -> AddressPage:
    payload = await GET_ADDRESSES.call(
        mcp, {"page": page, "pageSize": page_size, "selectedAddressId": selected_address_id}
    )
    return parse(AddressPage, payload, tool_name=GET_ADDRESSES.name)


async def search_restaurants(
    mcp: SwiggyMcp,
    *,
    query: str,
    address_id: str,
    offset: int | None = None,
    filters: list[str] | None = None,
    sort_key: str | None = None,
) -> RestaurantSearch:
    payload = await SEARCH_RESTAURANTS.call(
        mcp,
        {
            "query": query,
            "addressId": address_id,
            "offset": offset,
            "filters": filters,
            "sortKey": sort_key,
        },
    )
    return parse(RestaurantSearch, payload, tool_name=SEARCH_RESTAURANTS.name)


async def get_restaurant_menu(
    mcp: SwiggyMcp, *, restaurant_id: str, address_id: str, page: int = 1, page_size: int = 8
) -> Menu:
    payload = await GET_RESTAURANT_MENU.call(
        mcp,
        {
            "restaurantId": restaurant_id,
            "addressId": address_id,
            "page": page,
            "pageSize": page_size,
        },
    )
    return parse(Menu, payload, tool_name=GET_RESTAURANT_MENU.name)


async def search_menu(
    mcp: SwiggyMcp,
    *,
    query: str,
    address_id: str,
    restaurant_id: str | None = None,
    veg_only: bool = False,
    offset: int | None = None,
) -> MenuSearch:
    payload = await SEARCH_MENU.call(
        mcp,
        {
            "query": query,
            "addressId": address_id,
            "restaurantIdOfAddedItem": restaurant_id,
            "vegFilter": 1 if veg_only else None,
            "offset": offset,
        },
    )
    return parse(MenuSearch, payload, tool_name=SEARCH_MENU.name)


async def flush_food_cart(mcp: SwiggyMcp) -> None:
    await FLUSH_FOOD_CART.call(mcp, {})


async def update_food_cart(
    mcp: SwiggyMcp,
    *,
    restaurant_id: str,
    address_id: str,
    lines: list[CartLineIn],
    restaurant_name: str | None = None,
) -> Cart:
    """Sets the whole cart. A different restaurant silently REPLACES the user's cart (live
    finding 5); room sync must flush first (`sync_cart`)."""
    payload = await UPDATE_FOOD_CART.call(
        mcp,
        {
            "restaurantId": restaurant_id,
            "addressId": address_id,
            "restaurantName": restaurant_name,
            "cartItems": [line.to_arg() for line in lines],
        },
    )
    return parse(Cart, payload, tool_name=UPDATE_FOOD_CART.name)


async def get_food_cart(
    mcp: SwiggyMcp, *, address_id: str, restaurant_name: str | None = None
) -> Cart:
    payload = await GET_FOOD_CART.call(
        mcp, {"addressId": address_id, "restaurantName": restaurant_name}
    )
    return parse(Cart, payload, tool_name=GET_FOOD_CART.name)


async def sync_cart(
    mcp: SwiggyMcp,
    *,
    restaurant_id: str,
    address_id: str,
    lines: list[CartLineIn],
    restaurant_name: str | None = None,
) -> Cart:
    """ADR 0015 §5 steps 2-4: flush, update, then re-read the cart Swiggy actually holds."""
    await flush_food_cart(mcp)
    await update_food_cart(
        mcp,
        restaurant_id=restaurant_id,
        address_id=address_id,
        lines=lines,
        restaurant_name=restaurant_name,
    )
    return await get_food_cart(mcp, address_id=address_id, restaurant_name=restaurant_name)


async def fetch_food_coupons(
    mcp: SwiggyMcp, *, restaurant_id: str, address_id: str, coupon_code: str | None = None
) -> CouponList:
    payload = await FETCH_FOOD_COUPONS.call(
        mcp, {"restaurantId": restaurant_id, "addressId": address_id, "couponCode": coupon_code}
    )
    return parse(CouponList, payload, tool_name=FETCH_FOOD_COUPONS.name)


async def apply_food_coupon(
    mcp: SwiggyMcp, *, coupon_code: str, address_id: str, cart_id: str | None = None
) -> Cart:
    payload = await APPLY_FOOD_COUPON.call(
        mcp, {"couponCode": coupon_code, "addressId": address_id, "cartId": cart_id}
    )
    return parse(Cart, payload, tool_name=APPLY_FOOD_COUPON.name)


async def get_payment_options(mcp: SwiggyMcp, *, address_id: str) -> PaymentOptions:
    payload = await GET_PAYMENT_OPTIONS.call(mcp, {"addressId": address_id})
    return parse(PaymentOptions, payload, tool_name=GET_PAYMENT_OPTIONS.name)


async def place_food_order(
    mcp: SwiggyMcp,
    *,
    address_id: str,
    payment_method: Literal["Cash", "UPI"],
    generate_upi_qr: bool | None = None,
    intent_app: str | None = None,
    note_to_restaurant: str | None = None,
) -> PlaceResult:
    """**Human-only in live mode. Never auto-retried.** Callers must hold a consumed confirmation
    token and use swiggy.tools.flows (or drop.services.placement) for ambiguous outcomes."""
    payload = await PLACE_FOOD_ORDER.call(
        mcp,
        {
            "addressId": address_id,
            "paymentMethod": payment_method,
            "generateUPIQR": generate_upi_qr,
            "intentApp": intent_app,
            "noteToRestaurant": note_to_restaurant,
        },
    )
    return parse(PlaceResult, payload, tool_name=PLACE_FOOD_ORDER.name)


async def get_food_orders(
    mcp: SwiggyMcp, *, address_id: str, active_only: bool = False, order_count: int = 5
) -> FoodOrders:
    payload = await GET_FOOD_ORDERS.call(
        mcp, {"addressId": address_id, "activeOnly": active_only, "orderCount": order_count}
    )
    return parse(FoodOrders, payload, tool_name=GET_FOOD_ORDERS.name)


async def get_food_order_details(mcp: SwiggyMcp, *, order_id: str) -> FoodOrderDetails:
    payload = await GET_FOOD_ORDER_DETAILS.call(mcp, {"orderId": order_id})
    return parse(FoodOrderDetails, payload, tool_name=GET_FOOD_ORDER_DETAILS.name)


async def track_food_order(mcp: SwiggyMcp, *, order_id: str | None = None) -> Tracking:
    """Callers must not poll faster than every 10 s per order (swiggy.services.tracking)."""
    payload = await TRACK_FOOD_ORDER.call(mcp, {"orderId": order_id})
    return parse(Tracking, payload, tool_name=TRACK_FOOD_ORDER.name)
