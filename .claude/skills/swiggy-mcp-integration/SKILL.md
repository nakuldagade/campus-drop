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
- Refresh when 60 s or less remain: `POST /auth/token` with `{grant_type: "refresh_token", refresh_token}` (live also allows an optional `user_id`, which must match the issued user; we omit it).
  - Refresh tokens **rotate**: persist the new one atomically with `select_for_update`.
  - `invalid_grant` means re-authorize; do not retry. `500` means retry with backoff.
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

Read results from `structuredContent` first, else the first content block (parse `text` as JSON when it parses).

## Retry policy (`apps/api/swiggy/retry.py`)
- **Safe to retry** (exponential backoff: 500 ms base, doubling, up to 30% jitter, max 4 attempts, 30 s wall clock):
  - Live pages disagree: the errors page says up to 5 retries with an 8 s cap; ship-to-production says 4 attempts, 30 s wall clock. We use the stricter one (ADR 0006) until Swiggy confirms.
  - Reads: `get_addresses`, `search_restaurants`, `get_restaurant_menu`, `search_menu`, `get_food_cart`, `fetch_food_coupons`, `get_food_orders`, `track_food_order`, `get_payment_options`, and all `search_*`/`get_*`/`discover_*` tools.
  - Cart mutations that set absolute state: `update_food_cart`, `flush_food_cart`, `apply_food_coupon`.
- **Never auto-retry**: `place_food_order`, `checkout`, `book_table`, `place_event_order`.
  - Use check-then-retry: wait 2–5 s, call `get_food_orders` (or the server's equivalent), and retry once only if the order definitely does not exist.
  - Guard with a DB row lock on the room and a status transition `AWAITING_CONFIRM → PLACING`. A second request in `PLACING` returns 409.

## Tool registry
- Call `tools/list` per server and cache name → JSON Schema for 10 min. **`tools/list` is per user** and may omit or add tools: cache per connection, never share between users, never hard-code a tool list.
- Validate arguments with `jsonschema` before calling. Fail fast with `SwiggyClientError` if a tool we depend on disappears, and alert in logs.
- Typed wrappers live in `apps/api/swiggy/tools/<server>.py`: one async function per tool we use, with Pydantic models (`model_config = ConfigDict(extra="allow")`) and tolerant parsing.
- Use the `new-mcp-tool` skill to add a wrapper.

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
   - A backend loop runs `check_payment_status(paasId, orderId, addressId, cartId, lat, lng)`, a long-poll of about 19 s, at `pollingIntervalInMs` until `maxTimeToPollForInMs`.
   - Run the loop in a request-scoped async task that the frontend triggers by polling `GET orders/{id}/payment-status`. Each call does at most one long-poll, which keeps it serverless-friendly.

   Terminal status handling:

   | Status | Action |
   |---|---|
   | `success` / `paid` | Placed. Confirmation is usually already done (`data.confirmed`). |
   | `failed` | Don't confirm. Offer `get_payment_options` again on the same cart. |
   | `cancelled` | Tell the user. Don't retry; a refund applies if they paid. |
   | `cart_changed` | Not placed. Move the room to `CART_CHANGED`; the user reviews and places again. |
   | `refund-initiated` | Tell the user; don't retry. |
   | `pending` at the cap | Call `confirm_order(orderId, addressId, cartId, lat, lng)` **once**. |

10. `track_food_order(orderId)` at intervals of **10 s or more**. Read `orders[0].orderStatus` and `etaText`.
11. Never ask the user for a UPI ID. Fall back to Cash where UPI is unavailable. Scenes never offers Cash.

## Dineout and Scenes
- Dineout: `search_restaurants_dineout`, `get_restaurant_details`, `get_available_slots`, then confirmation token, then `book_table`. Check status with `get_booking_status`.
- Scenes: `discover_events`, `search_events`, `get_event_details`, `list_event_shows`, `create_event_cart`, then confirmation token, then `place_event_order`. Scenes is prepaid only.

## Fake MCP server (`apps/fake-mcp`)
- A `FastMCP` server over Streamable HTTP that exposes the **same tool names and input schemas** as live, from `fixtures/tools_<server>.json` (recorded from live `tools/list`).
- Responses come from scrubbed fixtures: fictional restaurants such as "Fixture Biryani House" and no real user data.
- Fake OAuth endpoints mirror the live paths so the OAuth code is exercised in CI.
- Scenario switches via header `X-Fake-Scenario` cover: `closed_restaurant`, `min_order`, `cart_changed`, `upi_pending_then_paid`, `rate_limited`, `token_expired`, `server_error`.

## Compliance and brand checks for any Swiggy feature
- Show "Powered by Swiggy" near results, cart, confirmation and tracking.
- Use Swiggy data only for the current task. Never persist full tool responses; store only the IDs and snapshots the feature needs (for example the pricing snapshot at placement).
