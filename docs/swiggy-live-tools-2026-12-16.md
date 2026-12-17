# Swiggy MCP: live tool contract (transcribed 2026-12-16)

Source: live `tools/list` for Food, Dineout and Scenes. The team signed in through Claude Code `/mcp` and the input schemas were read from that session. No tool was called. Instamart was not transcribed because M1–M3 do not use it.

**Status:** this replaces the "public docs, PROVISIONAL" fixtures for the tools listed below. Where this conflicts with the skills or the kit, this file wins (BUILD_PROMPT §15). The fake-MCP fixtures must match these input schemas.

Notation: `req` = required; `opt` = optional; `a|b` = one of.

## Findings that change our design

1. **`check_payment_status` returns instantly.** It is no longer a ~19 s long-poll, which resolves the M1 open question.
   - We poll it ourselves, no faster than every 5 s, with a 5-minute wall-clock cap.
   - On a terminal status (SUCCESS/PAID or FAILED), the call itself settles the order. We call `confirm_order` only when the response asks for it, or once at the wall-clock cap while still PENDING.
   - Never call `confirm_order` on FAILED or REFUND-INITIATED.
2. **The place response carries the payment handles.**
   - `place_food_order` with UPI returns `status=PENDING_PAYMENT` plus `orderId`, `paasId` and `cartId`, and sometimes `lat`/`lng`.
   - Echo `orderId`, `addressId` and `cartId` (plus `lat`/`lng` only if returned) into `check_payment_status` and `confirm_order`.
   - **Never present PENDING_PAYMENT as placed.**
3. **Payment options come from a single source.**
   - `get_payment_options` returns `platforms.mobile.methods[].id`, which is echoed byte-for-byte as `intentApp`.
   - It also returns `platforms.desktop.methods[]`, which means `generateUPIQR=true`, and `cod`, which means `paymentMethod="Cash"`, plus `allMethods[]`.
   - If UPI is unavailable, the `platforms` field is omitted.
   - `paymentMethod` must be explicit for UPI-eligible users.
4. **Swiggy has no cart-value limit.**
   - The `place_food_order` description says there is no cart-value limit.
   - Our ₹1,000 cap (CLAUDE.md rule 4) is **our** product rule and stays.
   - Record this in `docs/swiggy-dependencies.md` as "our policy, not a Swiggy limit".
5. **One restaurant per cart is enforced by replacement.**
   - `update_food_cart` with a different `restaurantId` silently replaces the whole cart.
   - Before syncing a room, always call `flush_food_cart` (or check `get_food_cart`) so the host's personal cart is not merged.
   - The host must be told that their Swiggy cart will be replaced.
6. **Read coupon and price fields carefully.**
   - `offers.coupon_applied` with `coupon_discount=0` means the coupon was only *suggested*. Never show it as applied.
   - The meaning of `pricing.item_total` depends on `pricing.item_total_strike_off` (true = post-discount, false = pre-discount, absent = assume neither).
   - Show `to_pay` from the cart; never recompute it.
   - `fetch_food_coupons`: recommend only COD-valid coupons when the method is COD.
7. **Address.**
   - Food tools take `addressId`; coordinates are resolved server-side.
   - We never create addresses: `create_address` needs a phone number, so it is out of scope.
   - The host picks a saved Swiggy address (`get_addresses`, 10 per page, `defaultAddressId` + `resolutionSource`) that is at the campus.
   - With several addresses, the host must confirm one.
8. **Cancellation.** No tool supports it. Copy: "Cancel from the Swiggy app." Never show a phone number.
9. **Widget-only or internal tools that we do not use:**
   - `get_food_delivery_status` (internal ETA widget; use `track_food_order`);
   - `render_restaurants_dineout`;
   - `report_error`;
   - `create_address` and `delete_address`;
   - the `finalize` argument of `check_payment_status`.
10. **Check-then-retry lookups:**
    - Food: `get_food_orders(addressId, activeOnly=true)`.
    - Dineout: `get_booking_status(orderId)`, which needs the orderId. With no orderId we cannot check, so the user must look in the Swiggy app.
    - Scenes: `get_event_booking_status(orderId)`, with the same caveat.

## Food (`/food`)

| Tool | Args | Notes |
|---|---|---|
| `search_restaurants` | `query` req (1–256); `addressId` (`^[A-Za-z0-9_-]+$`, ≤64) or `latitude`+`longitude`; `offset` (0–10000); `filters`, `sortKey` (echo from `availableFilters` / `sorts` only); additionalProperties true | Each restaurant: `availabilityStatus` OPEN/CLOSED/UNAVAILABLE, `distanceKm`; response may have `nextOffset` |
| `search_menu` | `query` req; `addressId` or lat/lng; `restaurantIdOfAddedItem`; `vegFilter` 0 or 1; `offset`; additionalProperties true | Items carry EITHER `variations` OR `variantsV2`, plus addons. `nextOffset` paging |
| `get_restaurant_menu` | `restaurantId` req, `addressId` req; `page` ≥1; `pageSize` 1–8 (default 5) | Restaurant info + `categories[]` (items[] or subcategories[].items[]); customisation flags only |
| `update_food_cart` | `restaurantId` req, `cartItems` req: `[{menu_item_id req, quantity req, variants?[{group_id, variation_id}], variantsV2?[{group_id req, variation_id req}], addons?[{choice_id, group_id, name?, price?}]}]`; `addressId` or lat/lng; `restaurantName`; `cutleryOptIn` | Returns the full cart. Addon keys must be snake_case. Different restaurant → cart replaced |
| `get_food_cart` | `addressId` req; `restaurantName` opt | `items[]` (`subtotal`, `final_price`, `valid_addons`), `pricing` (`item_total`, `item_total_strike_off`, fees, `to_pay`), `offers.coupon_applied` |
| `flush_food_cart` | none | Empties the cart |
| `fetch_food_coupons` | `restaurantId` req, `addressId` req; `couponCode` opt | Best coupons, more offers and payment offers, each with applicability and discount |
| `apply_food_coupon` | `couponCode` req, `addressId` req; `cartId` opt | Returns the updated cart |
| `get_payment_options` | `addressId` (Food, recommended); `cartAmount` deprecated | See finding 3 |
| `place_food_order` | `addressId` req; `paymentMethod` ("Cash" or "UPI"); `intentApp`; `generateUPIQR`; `noteToRestaurant` | **Human-only in live mode.** COD returns placed; UPI returns PENDING_PAYMENT + `paasId`/`orderId`/`cartId` |
| `check_payment_status` | `paasId` req; `orderId`, `addressId`, `cartId`, `lat`, `lng` (Food echo) | Instant. SUCCESS/PAID, FAILED, REFUND-INITIATED, PENDING |
| `confirm_order` | `orderId` req; Food: `addressId` (+`cartId`, `lat`/`lng` echo); IM/Dineout: `paasId` | Idempotent. See finding 1 |
| `get_food_orders` | `addressId` req; `activeOnly` (default false); `orderCount` (default 5, max 15) | Spans all addresses, newest first |
| `get_food_order_details` | `orderId` req | |
| `track_food_order` | `orderId` opt (omit = all active) | Status, ETA, `trackUrl` |
| `get_addresses` | `page`, `pageSize` (≤10); `explicitAddressId`, `selectedAddressId`; `latitude`+`longitude` hint | `pagination{page,pageSize,total,totalPages,hasMore}`, `defaultAddressId`, `resolutionSource` |

## Dineout (`/dineout`)

| Tool | Args | Notes |
|---|---|---|
| `search_restaurants_dineout` | `query` req (one term), `latitude` req, `longitude` req; `limit` 1–30; `offset`; `filters` (`group:value`, echoed); `sortKey`; `entityType` | Cuisines, rating, cost for two, distance, offers, bookable deals |
| `get_restaurant_details` | `restaurantId`, `latitude`, `longitude` req | |
| `get_available_slots` | `restaurantId`, `date` (YYYY-MM-DD), `latitude`, `longitude` req | 7 days per call. Slot: `dateStr`, `reservationTime` (epoch), `displayTime`, `slotGroupName`, `deals[]{slotId, itemId "restaurantId-ticketId", title, isFree, bookingPrice}` |
| `book_table` | `restaurantId`, `slotId`, `itemId`, `reservationTime`, `guestCount` (1–20), `latitude`, `longitude` req; `paymentMethod` Cash or UPI; `cartKey`, `intentApp`, `generateUPIQR` (paid deals) | **Human-only in live mode.** FREE deal: books in one step. PAID: `create_cart(DEAL_TICKET_PURCHASE)` → `get_payment_options` → `book_table(UPI)` → PENDING_PAYMENT. Never retry blindly |
| `create_cart` | `restaurantId`, `cartType` (DEAL_TICKET_PURCHASE or DINEOUT), `latitude`, `longitude` req; `slotId`, `itemId`, `reservationTime`, `guestCount` for bookings | Returns `cartKey` |
| `get_booking_status` | `orderId` req | confirmed, cancelled or completed |

## Scenes (`/scenes`)

| Tool | Args | Notes |
|---|---|---|
| `discover_events` | `latitude`+`longitude` or `addressId` | Event cards + collection chips (genre IDs) |
| `get_events_collection` | `collectionIdentifier` req; location opt | |
| `search_events` | `query` req; location opt | At most 4 suggestions; for a named artist or show only |
| `get_event_details` | `eventId` req; lat/lng or `addressId` | Gives `venueId`, venue, `upcomingDate`, price |
| `list_event_shows` | `eventId` req; `venueId`; lat/lng or `addressId`; date and show windows (≤30 d, ≤5 d) | Per show: `show_time_ist` (display), `show_time_unix` (pass through unchanged), tickets and prices |
| `create_event_cart` | `venueId`, `showId`, `ticketId`, `showTime`, `guestCount` (1–20), `latitude`, `longitude` req | `checkoutMode` FREE, UPI or UNAVAILABLE; `cartKey` |
| `get_payment_options` | **`cartKey` req** for Scenes | |
| `place_event_order` | `cartKey`, `paymentMethod` (UPI or FREE) req; UPI: `intentApp` or `generateUPIQR`; FREE: echo `venueId`, `showId`, `ticketId`, `showTime`, `guestCount`, lat/lng | **Human-only in live mode.** Returns `paasId`, `orderId`, `upiIntentUrl`, `isQrFlow`, `maxTimeToPollForInMs`. Prepaid only (no COD) |
| `get_event_booking_status` | `orderId` req | |
