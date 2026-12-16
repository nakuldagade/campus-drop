"""Fake Food server behaviour (search, menu, cart, coupons, payment options, orders, tracking)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fake_mcp.domain import ToolFailureError, catalog
from fake_mcp.domain.world import CartLine, FoodCart, Order, Payment, new_id

if TYPE_CHECKING:
    from fake_mcp.domain import CallContext, Handler

CLOSED_MESSAGE = "Restaurant is closed right now"
OOS_MESSAGE = "Item is out of stock"
CART_CHANGED_MESSAGE = "Your cart has changed. Review the cart before placing the order."
CART_CHANGED_BUMP = 12.0
INACTIVE = frozenset({"DELIVERED", "CANCELLED", "PAYMENT_FAILED"})
PAGE_SIZE_SEARCH = 10


def _money(value: float) -> float:
    return round(value + 1e-9, 2)


# ---------------------------------------------------------------------------------- views
def _availability(rest: catalog.Restaurant, ctx: CallContext) -> str:
    if ctx.has("closed_restaurant") and rest.availability == "OPEN":
        return "CLOSED"
    return rest.availability


def _in_stock(item: catalog.MenuItem, ctx: CallContext) -> bool:
    return item.in_stock and not (item.oos_candidate and ctx.has("item_out_of_stock"))


def _variations(item: catalog.MenuItem) -> list[dict[str, Any]]:
    """Legacy flat `variations[]` as seen live: {name, id, groupId, price?, isVeg, default?,
    inStock?}. `price` is additive and omitted for ₹0; `inStock` is 1 or absent."""
    out = []
    for group in (*item.variations, *item.variants_v2):
        for var in group.variations:
            row: dict[str, Any] = {
                "name": var.name,
                "id": var.variation_id,
                "groupId": group.group_id,
                "isVeg": item.is_veg,
            }
            if var.price:
                row["price"] = var.price
            if group.default == var.variation_id:
                row["default"] = 1
            if var.in_stock:
                row["inStock"] = 1
            out.append(row)
    return out


def _addon_groups(item: catalog.MenuItem) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for addon in item.addons:
        group = groups.setdefault(
            addon.group_id,
            {
                "groupId": addon.group_id,
                "groupName": "Extras",
                "choices": [],
                "maxAddons": 3,
                "maxFreeAddons": 0,
                "minAddons": item.min_addons,
            },
        )
        group["choices"].append({"id": addon.choice_id, "name": addon.name, "price": addon.price})
    return list(groups.values())


def _item_view(item: catalog.MenuItem, ctx: CallContext) -> dict[str, Any]:
    rest = next(r for r in catalog.RESTAURANTS if item in r.items)
    view: dict[str, Any] = {
        "menu_item_id": item.id,
        "name": item.name,
        "price": item.price,
        "isVeg": item.is_veg,
        "rating": item.rating,
        "totalRatings": "13",
        "hasVariants": bool(item.variations or item.variants_v2),
        "hasAddons": bool(item.addons),
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
    }
    if _in_stock(item, ctx):
        view["inStock"] = 1  # live: 1 or the key is absent
    if view["hasVariants"]:
        view["priceModel"] = "additive"
        view["variations"] = _variations(item)
    if item.addons:
        view["addons"] = _addon_groups(item)
    return view


def _restaurant_view(rest: catalog.Restaurant, ctx: CallContext) -> dict[str, Any]:
    """Live shape: no restaurant-level veg flag; costForTwo and totalRatings are display text."""
    return {
        "id": rest.id,
        "name": rest.name,
        "cuisines": list(rest.cuisines),
        "avgRating": rest.rating,
        "totalRatings": "1.2K+",
        "costForTwo": f"₹{rest.cost_for_two} for two",
        "areaName": "Sample Nagar",
        "distanceKm": rest.distance_km,
        "deliveryTimeMinutes": rest.eta_min,
        "deliveryTimeRange": f"{rest.eta_min - 5}-{rest.eta_min + 5} MINS",
        "availabilityStatus": _availability(rest, ctx),
    }


def _require_restaurant(restaurant_id: str) -> catalog.Restaurant:
    rest = catalog.restaurant(restaurant_id)
    if rest is None:
        raise ToolFailureError("Invalid restaurantId")
    return rest


def _require_address(address_id: str | None) -> dict[str, Any]:
    address = next((a for a in catalog.ADDRESSES if a["id"] == address_id), None)
    if address is None:
        raise ToolFailureError("Invalid addressId")
    return address


# ---------------------------------------------------------------------------------- search/menu
def search_restaurants(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    if "addressId" in args:
        _require_address(args["addressId"])
    query = str(args["query"]).lower()
    matches = [
        r
        for r in catalog.RESTAURANTS
        if query in r.name.lower() or any(query in c.lower() for c in r.cuisines)
    ] or list(catalog.RESTAURANTS)
    if "filter-pure-veg" in args.get("filters", []):
        matches = [r for r in matches if r.pure_veg]
    if args.get("sortKey") == "sort-distance":
        matches.sort(key=lambda r: r.distance_km)
    offset = int(args.get("offset", 0))
    page = matches[offset : offset + PAGE_SIZE_SEARCH]
    nxt = offset + PAGE_SIZE_SEARCH
    return {
        "restaurants": [_restaurant_view(r, ctx) for r in page],
        "dishes": [],
        "total": len(matches),
        "totalRestaurants": len(matches),
        "totalDishes": 0,
        "query": args["query"],
        "hasMore": nxt < len(matches),
        "nextOffset": nxt if nxt < len(matches) else None,
        "availableFilters": [{"id": "filter-pure-veg", "label": "Pure veg"}],
        "sorts": [{"key": "sort-distance", "label": "Distance"}],
    }


def get_restaurant_menu(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    _require_address(args["addressId"])
    rest = _require_restaurant(args["restaurantId"])
    categories: dict[str, dict[str, Any]] = {}
    for item in rest.items:
        cat = categories.setdefault(item.category, {"name": item.category, "items": []})
        if item.subcategory:
            subs = cat.setdefault("subcategories", [])
            sub = next((s for s in subs if s["name"] == item.subcategory), None)
            if sub is None:
                sub = {"name": item.subcategory, "items": []}
                subs.append(sub)
            sub["items"].append(_item_view(item, ctx))
        else:
            cat["items"].append(_item_view(item, ctx))
    ordered = list(categories.values())
    page = int(args.get("page", 1))
    size = int(args.get("pageSize", 5))
    start = (page - 1) * size
    return {
        "restaurant": _restaurant_view(rest, ctx),
        "categories": ordered[start : start + size],
        "page": page,
        "pageSize": size,
        "hasMore": start + size < len(ordered),
    }


def search_menu(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    query = str(args["query"]).lower()
    scope = args.get("restaurantIdOfAddedItem")
    veg_only = int(args.get("vegFilter", 0)) == 1
    found: list[dict[str, Any]] = []
    for rest in catalog.RESTAURANTS:
        if scope and rest.id != scope:
            continue
        for item in rest.items:
            if query not in item.name.lower() and query not in item.category.lower():
                continue
            if veg_only and not item.is_veg:
                continue
            found.append(_item_view(item, ctx))
    offset = int(args.get("offset", 0))
    page = found[offset : offset + PAGE_SIZE_SEARCH]
    nxt = offset + PAGE_SIZE_SEARCH
    return {
        "items": page,
        "total": len(found),
        "totalItems": len(found),
        "query": args["query"],
        "restaurantIdOfAddedItem": scope,
        "hasMore": nxt < len(found),
        "nextOffset": nxt if nxt < len(found) else None,
    }


# ---------------------------------------------------------------------------------- cart
def _line_price(
    rest_id: str, line: CartLine
) -> tuple[catalog.MenuItem, float, list[dict[str, Any]]]:
    item = catalog.menu_item(rest_id, line.menu_item_id)
    if item is None:
        raise ToolFailureError("Invalid menu_item_id")
    unit = item.price
    for chosen in [*line.variants, *line.variants_v2]:
        groups = item.variants_v2 or item.variations
        group = next((g for g in groups if g.group_id == chosen.get("group_id")), None)
        var = next(
            (
                v
                for v in (group.variations if group else ())
                if v.variation_id == chosen.get("variation_id")
            ),
            None,
        )
        if var is None:
            raise ToolFailureError("Invalid variation for menu item")
        unit += var.price
    valid_addons: list[dict[str, Any]] = []
    for chosen in line.addons:
        addon = next((a for a in item.addons if a.choice_id == chosen.get("choice_id")), None)
        if addon is None:
            raise ToolFailureError("Invalid addon choice")
        unit += addon.price
        valid_addons.append(
            {
                "choice_id": addon.choice_id,
                "group_id": addon.group_id,
                "name": addon.name,
                "price": addon.price,
            }
        )
    return item, unit, valid_addons


def _coupon_discount(code: str | None, item_total: float) -> float:
    coupon = next((c for c in catalog.COUPONS if c["code"] == code), None)
    if coupon is None or item_total < coupon["min_cart"]:
        return 0.0
    if "percent" in coupon:
        return _money(min(item_total * coupon["percent"] / 100, coupon["cap"]))
    return float(coupon["flat"])


def cart_view(cart: FoodCart | None, ctx: CallContext) -> dict[str, Any]:
    if cart is None or not cart.lines:
        return {"cartId": cart.cart_id if cart else None, "items": [], "pricing": {"to_pay": 0}}
    bump = CART_CHANGED_BUMP if ctx.has("cart_changed") else 0.0
    items = []
    item_total = 0.0
    for line in cart.lines:
        item, unit, valid_addons = _line_price(cart.restaurant_id, line)
        unit += bump
        subtotal = _money(unit * line.quantity)
        item_total += subtotal
        items.append(
            {
                "menu_item_id": item.id,
                "name": item.name,
                "quantity": line.quantity,
                "isVeg": item.is_veg,
                "inStock": _in_stock(item, ctx),
                "subtotal": subtotal,
                "final_price": subtotal,
                "valid_addons": valid_addons,
            }
        )
    item_total = _money(item_total)
    discount = _coupon_discount(cart.coupon, item_total)
    taxes = _money(item_total * catalog.TAX_RATE)
    to_pay = _money(
        item_total
        + catalog.DELIVERY_FEE
        + catalog.PLATFORM_FEE
        + catalog.PACKAGING_FEE
        + taxes
        - discount
    )
    applied = cart.coupon or catalog.SUGGESTED_COUPON
    return {
        "cartId": cart.cart_id,
        "restaurantId": cart.restaurant_id,
        "restaurantName": cart.restaurant_name,
        "items": items,
        "pricing": {
            "item_total": item_total,
            "item_total_strike_off": False,
            "delivery_fee": catalog.DELIVERY_FEE,
            "platform_fee": catalog.PLATFORM_FEE,
            "packaging_fee": catalog.PACKAGING_FEE,
            "taxes": taxes,
            "coupon_discount": discount,
            "to_pay": to_pay,
        },
        # coupon_discount 0 means the coupon is only suggested, not applied.
        "offers": {"coupon_applied": {"coupon_code": applied, "coupon_discount": discount}},
    }


def update_food_cart(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    rest = _require_restaurant(args["restaurantId"])
    if "addressId" in args:
        _require_address(args["addressId"])
    if _availability(rest, ctx) != "OPEN":
        raise ToolFailureError(CLOSED_MESSAGE)
    lines = []
    for raw in args["cartItems"]:
        qty = int(raw["quantity"])
        if qty <= 0:
            continue
        line = CartLine(
            menu_item_id=raw["menu_item_id"],
            quantity=qty,
            variants=list(raw.get("variants", [])),
            variants_v2=list(raw.get("variantsV2", [])),
            addons=list(raw.get("addons", [])),
        )
        item, _, _ = _line_price(rest.id, line)
        if not _in_stock(item, ctx):
            raise ToolFailureError(OOS_MESSAGE)
        chosen = {v.get("group_id") for v in [*line.variants, *line.variants_v2]}
        groups = item.variants_v2 or item.variations
        for group in groups:
            if group.group_id in chosen:
                continue
            if group.default is None:
                raise ToolFailureError("Invalid cartItems: choose a variant for this item")
            line.variants.append({"group_id": group.group_id, "variation_id": group.default})
        if len(line.addons) < item.min_addons:
            raise ToolFailureError("Invalid cartItems: choose an addon for this item")
        lines.append(line)
    world = ctx.world
    if world.cart is None or world.cart.restaurant_id != rest.id:
        # Different restaurant: the whole cart is replaced (live behaviour).
        world.cart = FoodCart(new_id("cart-fx"), rest.id, args.get("restaurantName", rest.name))
    world.cart.lines = lines
    return cart_view(world.cart, ctx)


def get_food_cart(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    _require_address(args["addressId"])
    return cart_view(ctx.world.cart, ctx)


def flush_food_cart(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    ctx.world.cart = None
    return {"flushed": True}


def fetch_food_coupons(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    _require_address(args["addressId"])
    _require_restaurant(args["restaurantId"])
    view = cart_view(ctx.world.cart, ctx)
    item_total = float(view["pricing"].get("item_total", 0))
    groups: dict[str, list[dict[str, Any]]] = {"best": [], "more": [], "payment": []}
    for coupon in catalog.COUPONS:
        if args.get("couponCode") and coupon["code"] != args["couponCode"]:
            continue
        applicable = item_total >= coupon["min_cart"]
        groups[coupon["kind"]].append(
            {
                "couponCode": coupon["code"],
                "title": coupon["title"],
                "applicable": applicable,
                "discount": _coupon_discount(coupon["code"], item_total) if applicable else 0,
                **({"codApplicable": coupon["cod"]} if "cod" in coupon else {}),
            }
        )
    return {
        "bestCoupons": groups["best"],
        "moreOffers": groups["more"],
        "paymentOffers": groups["payment"],
    }


def apply_food_coupon(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    _require_address(args["addressId"])
    cart = ctx.world.cart
    if cart is None or not cart.lines:
        raise ToolFailureError("Cart is empty")
    coupon = next((c for c in catalog.COUPONS if c["code"] == args["couponCode"]), None)
    if coupon is None:
        raise ToolFailureError("Invalid coupon code")
    item_total = float(cart_view(cart, ctx)["pricing"]["item_total"])
    if item_total < coupon["min_cart"]:
        raise ToolFailureError("Coupon not applicable: minimum order not met")
    cart.coupon = coupon["code"]
    return cart_view(cart, ctx)


def get_payment_options(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    if ctx.server == "scenes" and args["cartKey"] not in ctx.world.event_carts:
        raise ToolFailureError("Invalid cartKey")
    if ctx.server == "food" and (ctx.world.cart is None or not ctx.world.cart.lines):
        # Live sample (no cart): no methods, not eligible for agentic payment.
        return {
            "allMethods": [],
            "agenticPaymentEligible": False,
            "paymentAmount": None,
            "placeOrderToolName": "place_food_order",
        }
    mobile = [dict(m) for m in catalog.UPI_MOBILE_METHODS]
    desktop = [dict(m) for m in catalog.UPI_DESKTOP_METHODS]
    cod = ctx.server == "food"
    out: dict[str, Any] = {
        "allMethods": [
            *({"id": m["id"], "type": "UPI"} for m in mobile),
            *({"id": m["id"], "type": "UPI_QR"} for m in desktop),
            *([{"id": "Cash", "type": "COD"}] if cod else []),
        ]
    }
    upi = not ctx.has("upi_unavailable")
    out["agenticPaymentEligible"] = upi
    out["placeOrderToolName"] = {
        "food": "place_food_order",
        "dineout": "book_table",
        "scenes": "place_event_order",
    }.get(ctx.server)
    if upi:
        out["platforms"] = {"mobile": {"methods": mobile}, "desktop": {"methods": desktop}}
    if cod:
        out["cod"] = {"available": True, "paymentMethod": "Cash"}
    return out


# ---------------------------------------------------------------------------------- orders
def place_food_order(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    address = _require_address(args["addressId"])
    cart = ctx.world.cart
    if cart is None or not cart.lines:
        raise ToolFailureError("Cart is empty")
    rest = _require_restaurant(cart.restaurant_id)
    if _availability(rest, ctx) != "OPEN":
        raise ToolFailureError(CLOSED_MESSAGE)
    if ctx.has("cart_changed"):
        raise ToolFailureError(CART_CHANGED_MESSAGE)
    if ctx.has("place_rejected_min_order"):
        raise ToolFailureError("Minimum order value not met", report_id="FAKE-REPORT-MINORDER")
    view = cart_view(cart, ctx)
    if any(not line["inStock"] for line in view["items"]):
        raise ToolFailureError("An item in your cart is out of stock")
    method = args.get("paymentMethod")
    if method is None:
        raise ToolFailureError("Missing paymentMethod: choose Cash or UPI")
    coupon = next((c for c in catalog.COUPONS if c["code"] == cart.coupon), None)
    if method == "Cash" and coupon is not None and coupon.get("cod") is False:
        raise ToolFailureError("This coupon requires online payment")
    if method == "UPI":
        _require_upi_choice(args, ctx)
    order = Order(
        order_id=new_id("ord-fx"),
        server="food",
        status="PLACED" if method == "Cash" else "PENDING_PAYMENT",
        placed_at=ctx.now,
        total=float(view["pricing"]["to_pay"]),
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        payment_method=method,
        items=[
            {"name": i["name"], "quantity": i["quantity"], "price": i["subtotal"]}
            for i in view["items"]
        ],
        cart_id=cart.cart_id,
        address_id=address["id"],
    )
    if method == "Cash":
        order.track_start = ctx.now
    ctx.world.orders[order.order_id] = order
    ctx.world.cart = None
    if method == "Cash":
        return {
            "status": "PLACED",
            "orderId": order.order_id,
            "cartId": order.cart_id,
            "toPay": order.total,
        }
    payment = Payment(
        new_id("paas-fx"),
        order.order_id,
        "food",
        cart_id=order.cart_id,
        planned=planned_outcome(ctx),
    )
    ctx.world.payments[payment.paas_id] = payment
    return {
        "status": "PENDING_PAYMENT",
        "orderId": order.order_id,
        "paasId": payment.paas_id,
        "cartId": order.cart_id,
        "addressId": address["id"],
        "lat": address["lat"],
        "lng": address["lng"],
        "toPay": order.total,
        "pollingIntervalInMs": 5000,
        "maxTimeToPollForInMs": 300000,
        "bridgeUrl": f"{ctx.public_base}/_fake/pay/{payment.paas_id}",
    }


def _require_upi_choice(args: dict[str, Any], ctx: CallContext) -> None:
    if ctx.has("upi_unavailable"):
        raise ToolFailureError("UPI is not available for this order")
    ids = {m["id"] for m in catalog.UPI_MOBILE_METHODS}
    if args.get("generateUPIQR") is True:
        return
    if args.get("intentApp") not in ids:
        raise ToolFailureError("Invalid intentApp: choose a UPI app or the QR flow")


def planned_outcome(ctx: CallContext) -> str | None:
    for scenario, outcome in (
        ("upi_failed", "FAILED"),
        ("scenes_upi_failed", "FAILED"),
        ("upi_refund_initiated", "REFUND-INITIATED"),
        ("upi_pending_forever", "STUCK"),
        ("upi_requires_confirmation", "NEEDS_CONFIRM"),
    ):
        if ctx.has(scenario):
            return outcome
    return None


def _order_summary(order: Order) -> dict[str, Any]:
    return {
        "orderId": order.order_id,
        "restaurantId": order.restaurant_id,
        "restaurantName": order.restaurant_name,
        "status": order.status,
        "orderTotal": order.total,
        "paymentMethod": order.payment_method,
        "placedAt": int(order.placed_at),
        "isActive": order.status not in INACTIVE,
    }


def get_food_orders(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    _require_address(args["addressId"])
    for order in ctx.world.orders.values():
        refresh_timeline(order, ctx)
    orders = sorted(
        (o for o in ctx.world.orders.values() if o.server == "food"),
        key=lambda o: o.placed_at,
        reverse=True,
    )
    if args.get("activeOnly"):
        orders = [o for o in orders if o.status not in INACTIVE]
    count = int(args.get("orderCount", 5))
    return {"orders": [_order_summary(o) for o in orders[:count]]}


def _require_order(order_id: str, ctx: CallContext) -> Order:
    order = ctx.world.orders.get(order_id)
    if order is None or order.server != ctx.server:
        raise ToolFailureError("Invalid orderId")
    return order


def get_food_order_details(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    order = _require_order(args["orderId"], ctx)
    return {**_order_summary(order), "items": order.items, "pricing": {"to_pay": order.total}}


NOT_TRACKED = frozenset({"PENDING_PAYMENT", "PAYMENT_FAILED", "CANCELLED"})


def refresh_timeline(order: Order, ctx: CallContext) -> None:
    """Tracking timeline: one step per `track_step_seconds` (FAKE_TRACK_STEP_SECONDS) since the
    order was placed (COD) or paid (UPI)."""
    if order.server != "food" or order.status in NOT_TRACKED or order.track_start is None:
        return
    elapsed = max(0.0, ctx.now - order.track_start)
    step = min(int(elapsed // max(ctx.track_step_seconds, 0.001)), len(catalog.TRACK_STEPS) - 1)
    order.track_step = step
    order.status = catalog.TRACK_STEPS[step][0]


def _track_view(order: Order, ctx: CallContext) -> dict[str, Any]:
    refresh_timeline(order, ctx)
    if order.status in NOT_TRACKED:
        status, eta = order.status, ""
    else:
        status, eta = catalog.TRACK_STEPS[order.track_step]
    return {
        "orderId": order.order_id,
        "orderStatus": status,
        "etaText": eta,
        "trackUrl": f"{ctx.public_base}/_fake/track/{order.order_id}",
    }


def track_food_order(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    if "orderId" in args:
        return {
            "orders": [_track_view(_require_order(args["orderId"], ctx), ctx)],
            "statusMessage": "Tracking information retrieved successfully",
        }
    views = [_track_view(o, ctx) for o in ctx.world.orders.values() if o.server == "food"]
    return {
        "orders": [v for v in views if v["orderStatus"] not in INACTIVE],
        "statusMessage": "Tracking information retrieved successfully",
    }


def get_addresses(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    """Live shape: addresses, total, pagination, resolution{...}; no top-level defaultAddressId
    when there are no addresses (scenario no_saved_address)."""
    page = int(args.get("page", 1))
    size = int(args.get("pageSize", 10))
    rows = [] if ctx.has("no_saved_address") else list(catalog.ADDRESSES)
    start = (page - 1) * size
    chosen = args.get("explicitAddressId") or args.get("selectedAddressId")
    total_pages = max(1, -(-len(rows) // size)) if rows else 0
    pagination = {
        "page": page,
        "pageSize": size,
        "total": len(rows),
        "totalPages": total_pages,
        "hasMore": page < total_pages,
    }
    if not rows:
        return {
            "addresses": [],
            "total": 0,
            "pagination": pagination,
            "resolution": {
                "resolutionSource": "no_saved_address",
                "needsUserClarification": True,
                "candidateAddressIds": [],
            },
        }
    ids = [a["id"] for a in rows]
    explicit = chosen in ids
    return {
        "addresses": rows[start : start + size],
        "total": len(rows),
        "defaultAddressId": chosen if explicit else catalog.DEFAULT_ADDRESS_ID,
        "pagination": pagination,
        "resolution": {
            "resolutionSource": "explicit" if explicit else "default",
            "needsUserClarification": not explicit and len(rows) > 1,
            "candidateAddressIds": [] if explicit else ids,
        },
    }


HANDLERS: dict[str, Handler] = {
    "search_restaurants": search_restaurants,
    "get_restaurant_menu": get_restaurant_menu,
    "search_menu": search_menu,
    "update_food_cart": update_food_cart,
    "get_food_cart": get_food_cart,
    "flush_food_cart": flush_food_cart,
    "fetch_food_coupons": fetch_food_coupons,
    "apply_food_coupon": apply_food_coupon,
    "get_payment_options": get_payment_options,
    "place_food_order": place_food_order,
    "get_food_orders": get_food_orders,
    "get_food_order_details": get_food_order_details,
    "track_food_order": track_food_order,
    "get_addresses": get_addresses,
}
