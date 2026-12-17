---
name: swiggy-mcp-integration
description: Rules and patterns for every call to Swiggy MCP (Food, Instamart, Dineout, Scenes) from the Django backend - OAuth 2.1 PKCE with dynamic client registration, the token vault, Streamable HTTP client, typed tool wrappers, retries, idempotency, payment and tracking loops, and fake/live modes. Use whenever code touches apps/api/swiggy, apps/fake-mcp, or any Swiggy tool.
---

# Swiggy MCP integration (backend only)

The live docs at https://mcp.swiggy.com/builders/llms.txt and the live `tools/list` override anything here. If they differ, update this file.

## Endpoints and transport
- Servers: `https://mcp.swiggy.com/food`, `/im`, `/dineout`, `/scenes`. Use one MCP session per server.
- Transport: Streamable HTTP via the Python `mcp` SDK (`streamablehttp_client(url, headers=...)` → `ClientSession` → `await session.initialize()` → `call_tool`).
- `Authorization: Bearer <access_token>` is captured when the transport is created. After a refresh, **build a new transport**. Never reuse a started transport.
- The transport is stateless with no session ID, so generate a `correlation_id` (UUID4) per tool call and log it.
- `SWIGGY_MCP_BASE` comes from env. In `MCP_MODE=fake` it points at `http://localhost:8765`, and the code path is otherwise identical.

## OAuth 2.1 + PKCE (`apps/api/swiggy/oauth.py`)
- Discovery: `GET {base}/.well-known/oauth-authorization-server` (cache it).
- Client registration (once per environment): `POST {base}/auth/register` (RFC 7591) with our exact `redirect_uris`. Persist the returned `client_id` in `SwiggyOAuthClient`. You do not apply for a client ID.
  - Live docs (15 Dec) do **not** document the DCR request/response bodies or the logout body. We send the RFC 7591 fields; confirm against live and record the result here.
- Redirect URI rules: HTTPS, except `http://localhost` for local development. Matching is exact with no wildcards. New hosted URIs are registered by emailing builders@swiggy.in.
- Authorize: `GET {base}/auth/authorize` with `response_type=code`, `client_id`, `redirect_uri`, `code_challenge` (S256), `code_challenge_method=S256`, `state`, and `scope="mcp:tools mcp:resources mcp:prompts"` (the live example uses `scope=mcp:tools`; both are valid).
  - Store `state` and `code_verifier` server-side (DB or a signed session), bound to the app user, with a 10-minute expiry.
- Callback: verify `state`, then `POST {base}/auth/token` with a JSON body: `grant_type=authorization_code`, `code`, `code_verifier`, `redirect_uri`.
  - The live token examples show no `client_id`; we also send `client_id` (OAuth 2.1 public client). Drop it if live rejects it.
  - The code is single-use and expires in 120 s, so exchange it immediately.
- Store `access_token` and `refresh_token` **Fernet-encrypted**. Set `expires_at = now + expires_in`, always read from each response and never assumed.
  - Live examples: code grant `expires_in` 432000 (5 days); refresh grant 2592000 (30 days) and no `scope` (keep the stored one). The refresh token currently equals the new access token; persist both anyway.
  - If `expires_in` is missing, treat the token as expiring now (refresh on next use).
- Refresh when 60 s or less remain: `POST /auth/token` with `{grant_type: "refresh_token", refresh_token, client_id}` (live also allows an optional `user_id`, which must match the issued user; we omit it).
  - We send `client_id` on refresh as an OAuth 2.1 public client. **To verify live** (logged in `docs/swiggy-dependencies.md`); drop it if live rejects it.
  - Refresh tokens **rotate**: persist the new one atomically with `select_for_update`. Discovery runs before the row lock.
  - The refresh is bounded while the row is locked: at most 2 attempts, 2.5 s HTTP timeout each, 6 s total budget (below the per-call timeout). A 429 with a long `Retry-After` is not retried.
  - `invalid_grant` means re-authorize; do not retry. `500` means one retry with backoff inside the budget.
- Logout: `POST {base}/auth/logout`, then mark the connection revoked and delete the tokens.
- Never log tokens, codes or verifiers. Never send them to the frontend.

## Error handling (`apps/api/swiggy/errors.py`)

| Condition | Domain error | Action |
|---|---|---|
| HTTP 401 or JSON-RPC -32001 | `SwiggyAuthExpired` | Refresh once, rebuild the transport, retry once. If that fails, raise `SwiggyReauthRequired`. |
| 419 | `SwiggySessionRevoked` | Full re-authorization (phone and OTP). |
| 403 or -32003 | `SwiggyScopeError` | Re-authorize with full scopes. |
| 429 or -32000 | `SwiggyRateLimited(retry_after)` | Honour `Retry-After` (default 30 s). Don't stack it with backoff. |
| 5xx, -32603, transport failure | `SwiggyUpstreamError` | Retriable for safe tool classes only. |
| 400 (`Invalid…` / `Missing…`) and other 4xx | `SwiggyClientError` | Not retriable; our defect if args passed jsonschema. |
| `isError: true`, or HTTP 200 with `{success:false, error:{message, reportId?, reportHint?}}` | `SwiggyToolError(message, report_id)` | **Terminal, never retried.** Check both signals. Map known messages: restaurant closed, minimum order not met, coupon needs online payment. Log `reportId` only, never `message`/`reportHint`. |

Branch on HTTP or transport status. The error envelope has no symbolic code.

Read results from **both** `structuredContent` and the text block (parsed as JSON) and merge them, with `structuredContent` winning on conflicts (it is merged into `data` when the text has the `{success, data}` envelope). Live Dineout `get_available_slots` puts the slot list **only** in `structuredContent`; its text carries just a message.

## Retry policy (`apps/api/swiggy/retry.py`)
- **Safe to retry** (exponential backoff: 500 ms base, doubling, up to 30% jitter, max 4 attempts, 30 s wall clock):
  - Live pages disagree: the errors page says up to 5 retries with an 8 s cap; ship-to-production says 4 attempts, 30 s wall clock. We use the stricter one (ADR 0006) until Swiggy confirms.
  - Reads: `get_addresses`, `search_restaurants`, `get_restaurant_menu`, `search_menu`, `get_food_cart`, `fetch_food_coupons`, `get_food_orders`, `track_food_order`, `get_payment_options`, and all `search_*`/`get_*`/`discover_*` tools.
  - Cart mutations that set absolute state: `update_food_cart`, `flush_food_cart`, `apply_food_coupon`, Dineout `create_cart`, Scenes `create_event_cart`.
  - `check_payment_status` and `confirm_order` (idempotent on live, ADR 0016).
- **Never auto-retry**: `place_food_order`, `checkout`, `book_table`, `place_event_order`.
  - Use check-then-retry: wait 2–5 s, call `get_food_orders` (or the server's equivalent), and retry once only if the order definitely does not exist.
  - Guard with a DB row lock on the room and a status transition `AWAITING_CONFIRM → PLACING`. A second request in `PLACING` returns 409.

## Tool registry
- Call `tools/list` per server and cache name → JSON Schema for 10 min. **`tools/list` is per user** and may omit or add tools: cache per connection, never share between users, never hard-code a tool list.
- Validate arguments with `jsonschema` before calling. Fail fast with `SwiggyClientError` if a tool we depend on disappears, and alert in logs.
- Typed wrappers live in `apps/api/swiggy/tools/<server>.py`: one async function per tool we use, with Pydantic models (`model_config = ConfigDict(extra="allow")`) and tolerant parsing. See "Wrapper API" below.
- Use the `new-mcp-tool` skill to add a wrapper.

## Live findings (tools/list and samples, 2026-12-16)
Sources: `docs/swiggy-live-tools-2026-12-16.md`, `docs/swiggy-live-samples-2026-12-16.md`. These override the recipe below where they differ.
- **Money:** Food amounts are rupee JSON numbers. Convert at the boundary with `swiggy.tools.money.to_paise` (`Decimal(str(v)) * 100`); a sub-paise value raises `SwiggyClientError`. Scenes uses protobuf Money `{currencyCode, units: "349", nanos}`: paise = `int(units) * 100 + nanos // 10_000_000`.
- **₹1,000 cap is our policy, not Swiggy's** (`CART_CAP_PAISE = 100_000`). `update_food_cart` with a different restaurant replaces the cart, so `sync_cart` always flushes first.
- **Menu items:** `inStock` is `1` or absent; absent means unavailable. Variations are the legacy flat list `[{name, id, groupId, price?, isVeg, default?, inStock?}]` with additive prices. An item is orderable only if in stock, every variation group has an in-stock `default: 1` choice, and no addon group has `minAddons > 0`. Send the defaults as `variants: [{group_id, variation_id}]`. `variantsV2` was not seen live; items carrying it are not auto-ordered.
- **Addons:** `{groupId, groupName, choices: [{id, name, price}], maxAddons, maxFreeAddons}`.
- **search_restaurants:** no veg flag; `avgRating` is a number; `totalRatings` and `costForTwo` are display strings; ETA is `deliveryTimeMinutes` / `deliveryTimeRange`.
- **get_addresses** with no saved address: `{addresses: [], total, pagination, resolution: {resolutionSource: "no_saved_address", needsUserClarification, candidateAddressIds}}`.
- **get_payment_options** without a cart: `{allMethods: [], agenticPaymentEligible: false, paymentAmount: null, placeOrderToolName}`. Fill the cart first.
- **check_payment_status is instant** (not a long-poll): poll no faster than every 5 s (or `pollingIntervalInMs` if larger), for at most 5 minutes. Call `confirm_order` only when the status sets `requiresConfirmation`, or once at the cap while still pending; never on FAILED or REFUND-INITIATED. Echo `lat`/`lng` only if the place response returned them.
- **track_food_order:** `{orders: [], statusMessage}` when nothing is active.
- **Dineout search card:** `{id, name, cuisine[], locality, area, rating: {value: "4.6", count}, costForTwo, distance: "4 km", offers: [{offerTitle, offerDescription}], availableDeals[]}`.
- **Scenes:** `discover_events` returns `{events: [{eventId, eventName, venueName, area, date, price}], collectionChips}` with display strings. `list_event_shows` returns `eventShowListing.dateGroupedEventShow[].eventShow[]` with **string** show ids (`create_event_cart` wants `int(id)`), `show_time_unix`, tickets with Money prices and **HTML `tnc`** (render as text only). On-sale status is `ENTITIES_DISCOVERY_STATE_ON_SALE`. FREE orders must echo `venueId, showId, ticketId, showTime, guestCount, latitude, longitude`.

## Wrapper API (`apps/api/swiggy/tools/`)
Every wrapper is `async def name(mcp: SwiggyMcp, *, ...) -> Model`, validates against the cached schema through `SwiggyMcp.call_tool`, returns typed models with paise ints, and drops `None` args. `ToolRef.retry_class` is "safe" except the three placement tools ("never").
- `tools/__init__.py`: `ToolModel`, `ToolRef`, `TOOLS`, `parse[M]`, `unwrap`, `ensure_tools(mcp, server, names)` (fail loudly before a flow if a tool is missing).
- `money.py`: `to_paise`, `Paise`, `OptionalPaise`, `CART_CAP_PAISE`, `within_cap`.
- `food.py`: `get_addresses`, `search_restaurants`, `get_restaurant_menu`, `search_menu`, `flush_food_cart`, `update_food_cart`, `get_food_cart`, `sync_cart` (flush → update → get), `fetch_food_coupons`, `apply_food_coupon`, `get_payment_options`, `place_food_order` (never), `get_food_orders`, `get_food_order_details`, `track_food_order`. Models: `MenuItem.orderable`, `.default_line(qty)`, `Cart.to_pay_paise`, `CouponList.for_method/best`, `PaymentOptions.upi_qr_available/cod_available`, `PlaceResult.pending_payment`.
- `payments.py`: `PaymentHandles(server, paas_id, order_id, address_id, cart_id, echo_lat, echo_lng)`, `check_payment_status`, `confirm_order`, `PaymentStatus.state`.
- `dineout.py`: `search_restaurants_dineout`, `get_restaurant_details`, `get_available_slots`, `create_cart`, `get_payment_options`, `book_table` (never), `get_booking_status`. `BookingResult.outcome` is `confirmed`, `pending_payment` or `unknown` (resolve `unknown` with `get_booking_status`).
- `scenes.py`: `discover_events`, `get_events_collection`, `search_events`, `get_event_details`, `list_event_shows`, `create_event_cart`, `get_payment_options(cart_key)`, `place_event_order` (never), `get_event_booking_status`.
- `flows.py` (model-free; the caller persists the timestamps): `place_food_order_checked` (check-then-retry, at most 2 sends, `before_send` hook), `lookup_food_order`, `match_food_order`, `is_ambiguous_failure`, `advance_payment` (one check, at most one confirm, 5 s throttle, 5-minute cap), `track_if_due` (10 s per order).

## Food order journey (from the official recipe)
1. `get_addresses()`. Use `resolution.defaultAddressId`, else the Home address, else the first.
   - For Campus Drop, the host needs a saved address at SVKM DJSCE Gate 1.
   - Onboarding offers `create_address` only after the user confirms the details.
2. `search_restaurants(addressId, query)`. Keep `availabilityStatus == "OPEN"`.
3. `get_restaurant_menu(addressId, restaurantId, page)` (paginated, with `hasMore`), or `search_menu`. Keep `inStock` items.
4. `update_food_cart(addressId, restaurantId, restaurantName, cartItems=[{menu_item_id, quantity}])`.
   - One restaurant per cart; switching restaurants flushes it. Use `flush_food_cart` to start over.
5. Optionally `fetch_food_coupons(restaurantId, addressId)`, pick one with `applicable`, then `apply_food_coupon(couponCode=<coupon id>, addressId)`.
   - Under COD only COD-valid coupons appear.
6. `get_food_cart(addressId, restaurantName)` and read `data.pricing.to_pay`.
   - **Enforce `to_pay <= 100000` paise (₹1,000).**
7. Issue the **signed confirmation token**: an HMAC over `room_id`, cart lines, `to_pay` and `payment_method`, with a 5-minute expiry.
8. On a confirmed request, `place_food_order(addressId, paymentMethod="Cash")`, or `paymentMethod="UPI"` with `generateUPIQR=True`.
9. UPI: the response has `paasId`, `orderId`, `addressId`, `cartId`, `lat`, `lng`, `pollingIntervalInMs`, `maxTimeToPollForInMs` and `data.bridgeUrl`.
   - Return `bridgeUrl` to the frontend; it opens Swiggy's QR or "Open in UPI app" page.
   - The backend runs `check_payment_status(paasId, orderId, addressId, cartId, lat?, lng?)`. **Live: it returns instantly** (the recipe's 19 s long-poll was not observed), so poll at least 5 s apart for at most 5 minutes (`flows.advance_payment`).
   - The frontend triggers each step by polling `GET orders/{id}/payment-status`. Each call does at most one check, which keeps it serverless-friendly.

   Terminal status handling:

   | Status | Action |
   |---|---|
   | `success` / `paid` | Placed. Confirmation is usually already done (`data.confirmed`). |
   | `failed` | Don't confirm. Offer `get_payment_options` again on the same cart. |
   | `cancelled` | Tell the user. Don't retry; a refund applies if they paid. |
   | `cart_changed` | Not placed. Move the room to `CART_CHANGED`; the user reviews and places again. |
   | `refund-initiated` | Tell the user; don't retry. |
   | `requiresConfirmation` | Call `confirm_order` (idempotent on live). |
   | `pending` at the cap | Call `confirm_order(orderId, addressId, cartId, lat?, lng?)` **once**. Still pending after it: unconfirmed, tell the user to check the Swiggy app. |

10. `track_food_order(orderId)` at intervals of **10 s or more**. Read `orders[0].orderStatus` and `etaText`.
11. Never ask the user for a UPI ID. Fall back to Cash where UPI is unavailable. Scenes never offers Cash.

## Dineout and Scenes
- Dineout: `search_restaurants_dineout`, `get_restaurant_details`, `get_available_slots`, then confirmation token, then `book_table`. Free deals book in one step; paid deals need `create_cart` (`DEAL_TICKET_PURCHASE`) and `book_table(cartKey, paymentMethod="UPI")`, then the payment loop with `paasId`. Check status with `get_booking_status`. A `PROCESSING` reply with an `orderId` is resolved by status lookup; a timeout with no `orderId` is never resent (tell the user to check the app).
- Scenes: `discover_events`, `search_events`, `get_event_details`, `list_event_shows`, `create_event_cart`, then confirmation token, then `place_event_order`. Scenes is prepaid only (FREE or UPI, never Cash).

## Fake MCP server (`apps/fake-mcp`)
- A Starlette app with the low-level `mcp` server over stateless Streamable HTTP that exposes the **same tool names and input schemas** as live, from `fixtures/tools_<server>.json`. Food, Dineout and Scenes schemas were transcribed from live `tools/list` on 2026-12-16 (per-tool `_provenance`); Instamart is still provisional.
- Stateful per user (carts, orders, payments, bookings) with scrubbed, fictional data such as "Fixture Biryani House" and no real user data. Response shapes follow the live samples.
- Fake OAuth endpoints mirror the live paths so the OAuth code is exercised in CI.
- Scenarios: header `X-Fake-Scenario: a,b` (every call), or `POST /_fake/arm {scenario, count, tool?, user?, retry_after?}` (next N matching calls); `POST /_fake/reset`. A fake pay page at `/_fake/pay/{paasId}` lets a human or Playwright settle a UPI payment; tracking advances every `FAKE_TRACK_STEP_SECONDS`.
- Transport/auth scenarios: `token_expired`, `rpc_unauthenticated`, `session_revoked`, `forbidden`, `rpc_forbidden`, `rate_limited`, `rpc_rate_limited`, `server_error`, `rpc_internal`, `bad_request`, `tool_error`, `success_false`. Token endpoint (target `token`): `server_error`, `invalid_grant`, `no_expires_in`, `bad_json`.
- Domain scenarios: `cart_changed`, `closed_restaurant`, `item_out_of_stock`, `upi_unavailable`, `no_saved_address`, `place_timeout_created`, `place_timeout_not_created`, `place_lookup_fails`, `place_rejected_min_order`, `upi_pending_then_paid`, `upi_failed`, `upi_refund_initiated`, `upi_pending_forever`, `upi_requires_confirmation`, `scenes_upi_pending_then_paid`, `scenes_upi_failed`, `book_timeout_with_order_id`, `book_timeout_no_order_id`.

## Compliance and brand checks for any Swiggy feature
- Show "Powered by Swiggy" near results, cart, confirmation and tracking.
- Use Swiggy data only for the current task. Never persist full tool responses; store only the IDs and snapshots the feature needs (for example the pricing snapshot at placement).
