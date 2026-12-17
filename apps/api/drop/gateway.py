"""The only seam between the drop app and Swiggy (CLAUDE.md: use the swiggy wrappers only).

`FoodGateway` is a per-user facade over `swiggy.tools.food` / `swiggy.tools.payments`. Services
get it from `get_gateway(user_id)`; tests replace `_factory` with a scripted fake. Every call
returns the wrapper's typed models, so no raw MCP payload leaves this module.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol

from swiggy.client import SwiggyMcp
from swiggy.tools import ensure_tools, food

if TYPE_CHECKING:
    from collections.abc import Callable

    from swiggy.tools.payments import PaymentHandles

PlaceMethod = Literal["Cash", "UPI"]


class FoodGateway(Protocol):
    async def preflight(self) -> None: ...
    async def addresses(self, page: int) -> food.AddressPage: ...
    async def search_restaurants(
        self, query: str, address_id: str, offset: int | None
    ) -> food.RestaurantSearch: ...
    async def menu(self, restaurant_id: str, address_id: str, page: int) -> food.Menu: ...
    async def search_menu(
        self,
        query: str,
        address_id: str,
        restaurant_id: str | None,
        veg_only: bool,
        offset: int | None,
    ) -> food.MenuSearch: ...
    async def flush(self) -> None: ...
    async def sync_cart(
        self,
        restaurant_id: str,
        address_id: str,
        restaurant_name: str,
        lines: list[food.CartLineIn],
    ) -> food.Cart: ...
    async def get_cart(self, address_id: str, restaurant_name: str | None) -> food.Cart: ...
    async def coupons(self, restaurant_id: str, address_id: str) -> food.CouponList: ...
    async def apply_coupon(self, code: str, address_id: str, cart_id: str | None) -> food.Cart: ...
    async def payment_options(self, address_id: str) -> food.PaymentOptions: ...
    async def place(self, address_id: str, method: PlaceMethod) -> food.PlaceResult: ...
    async def check_payment(self, handles: PaymentHandles) -> food.PaymentStatus: ...
    async def confirm(self, handles: PaymentHandles) -> food.ConfirmResult: ...
    async def active_orders(self, address_id: str) -> food.FoodOrders: ...
    async def track(self, order_id: str) -> food.Tracking: ...


class SwiggyFoodGateway:
    def __init__(self, user_id: object, extra_headers: dict[str, str] | None = None) -> None:
        self.mcp = SwiggyMcp(user_id, extra_headers=extra_headers)

    async def preflight(self) -> None:
        """Fail before anything is sent: not connected, reauth needed or tool missing."""
        await self.mcp.grant()
        await ensure_tools(self.mcp, food.SERVER, food.DROP_FLOW_TOOLS)

    async def addresses(self, page: int) -> food.AddressPage:
        return await food.get_addresses(self.mcp, page=page, page_size=10)

    async def search_restaurants(
        self, query: str, address_id: str, offset: int | None
    ) -> food.RestaurantSearch:
        return await food.search_restaurants(
            self.mcp, query=query, address_id=address_id, offset=offset
        )

    async def menu(self, restaurant_id: str, address_id: str, page: int) -> food.Menu:
        return await food.get_restaurant_menu(
            self.mcp, restaurant_id=restaurant_id, address_id=address_id, page=page
        )

    async def search_menu(
        self,
        query: str,
        address_id: str,
        restaurant_id: str | None,
        veg_only: bool,
        offset: int | None,
    ) -> food.MenuSearch:
        return await food.search_menu(
            self.mcp,
            query=query,
            address_id=address_id,
            restaurant_id=restaurant_id,
            veg_only=veg_only,
            offset=offset,
        )

    async def flush(self) -> None:
        await food.flush_food_cart(self.mcp)

    async def sync_cart(
        self,
        restaurant_id: str,
        address_id: str,
        restaurant_name: str,
        lines: list[food.CartLineIn],
    ) -> food.Cart:
        return await food.sync_cart(
            self.mcp,
            restaurant_id=restaurant_id,
            address_id=address_id,
            lines=lines,
            restaurant_name=restaurant_name,
        )

    async def get_cart(self, address_id: str, restaurant_name: str | None) -> food.Cart:
        return await food.get_food_cart(
            self.mcp, address_id=address_id, restaurant_name=restaurant_name
        )

    async def coupons(self, restaurant_id: str, address_id: str) -> food.CouponList:
        return await food.fetch_food_coupons(
            self.mcp, restaurant_id=restaurant_id, address_id=address_id
        )

    async def apply_coupon(self, code: str, address_id: str, cart_id: str | None) -> food.Cart:
        return await food.apply_food_coupon(
            self.mcp, coupon_code=code, address_id=address_id, cart_id=cart_id
        )

    async def payment_options(self, address_id: str) -> food.PaymentOptions:
        return await food.get_payment_options(self.mcp, address_id=address_id)

    async def place(self, address_id: str, method: PlaceMethod) -> food.PlaceResult:
        return await food.place_food_order(
            self.mcp,
            address_id=address_id,
            payment_method=method,
            generate_upi_qr=True if method == "UPI" else None,
        )

    async def check_payment(self, handles: PaymentHandles) -> food.PaymentStatus:
        return await food.check_payment_status(self.mcp, handles)

    async def confirm(self, handles: PaymentHandles) -> food.ConfirmResult:
        return await food.confirm_order(self.mcp, handles)

    async def active_orders(self, address_id: str) -> food.FoodOrders:
        return await food.get_food_orders(
            self.mcp, address_id=address_id, active_only=True, order_count=10
        )

    async def track(self, order_id: str) -> food.Tracking:
        return await food.track_food_order(self.mcp, order_id=order_id)


if TYPE_CHECKING:
    GatewayFactory = Callable[[object], FoodGateway]


def _default_factory(user_id: object) -> FoodGateway:
    return SwiggyFoodGateway(user_id)


_factory: GatewayFactory = _default_factory


def get_gateway(user_id: object) -> FoodGateway:
    return _factory(user_id)


def set_factory(factory: GatewayFactory | None) -> None:
    """Tests only: replace (or with None restore) the gateway factory."""
    global _factory  # noqa: PLW0603
    _factory = factory or _default_factory
