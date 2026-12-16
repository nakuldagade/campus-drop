# ADR 0015: Room sync to the host's Swiggy cart (address, menu pricing, flush-first)

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1

## Context
Swiggy carts are per user and per restaurant. There is no shared cart; that is a Swiggy-internal dependency. Live findings:
- `update_food_cart` with a different `restaurantId` **silently replaces** the whole cart, so the host's personal cart could be merged or lost.
- Food tools take `addressId`. We never call `create_address`, because it needs a phone number. The host picks a saved address via `get_addresses` (10 per page, with `defaultAddressId` and `resolutionSource`).
- Items carry either `variations` or `variantsV2`, plus addons. `update_food_cart` addon keys are snake_case.
- `get_food_cart` returns `items[]`, `pricing` (`item_total`, `item_total_strike_off`, fees, `to_pay`) and `offers.coupon_applied`.
- Swiggy states **no cart-value limit**. Our ₹1,000 cap is our own product rule and stays.

## Decision
1. **Address:**
   - At `POST rooms`, the host picks a saved Swiggy address from `GET swiggy/addresses`. The UI pre-selects any address flagged `near_campus`; otherwise the host must pick one explicitly, with copy "Pick your saved SVKM DJSCE Gate 1 address. Add it in the Swiggy app if it's missing."
   - With several addresses, the host must confirm one.
   - We store only `address_id` on the room.
   - We never call `create_address` or `delete_address`.
2. **Cart replacement acknowledgement:**
   - Room creation and every sync require `replace_swiggy_cart_ack: true`. The UI shows "Syncing replaces everything in your Swiggy cart" as a checkbox at creation and as a notice on the sync step.
   - `cart_replace_ack_at` is stored.
3. **Menu and pricing source before sync:**
   - Line prices come from `get_restaurant_menu` / `search_menu`, using the **host's** token and the room's address. They are cached for 10 min in the Django cache, keyed `menu:{connection_id}:{restaurant_id}:{address_id}:{page}`, with a per-item index `menuitem:{connection_id}:{restaurant_id}:{address_id}:{menu_item_id}`.
   - The client never sends prices.
   - Members without Swiggy use `GET rooms/{code}/menu`. Using the host's token is purpose-limited to the room the host created.
4. **Orderable items (M1 scope):** in stock **and** no *required* variant group.
   - Items with optional addons are orderable without addons.
   - Items that require a variation are shown disabled: "Customise in a later version".
   - This keeps `cartItems` to `{menu_item_id, quantity}`.
5. **Sync (host only, after LOCKED):**
   1. Check `host-cart-busy`: no other room of this host is SYNCED through PENDING_PAYMENT. The partial unique index guards it too.
   2. `flush_food_cart()`.
   3. `update_food_cart(addressId, restaurantId, restaurantName, cartItems=merge(lines))`. `merge` sums quantities per `menu_item_id`, and quantities are capped at 20 per line by our validation.
   4. `get_food_cart(addressId, restaurantName)`.
   5. **Verify** that every merged id is present with an equal quantity. Missing or changed items give 409 `swiggy-cart-mismatch` with the ids, and the room stays LOCKED. The host then reduces lines (→ LOCKED) and re-syncs.
   6. Normalise into `SyncedCartOut`:
      - `to_pay_paise` comes from `pricing.to_pay` (never recomputed).
      - `item_total_basis` comes from `item_total_strike_off` (true → post-discount, false → pre-discount, absent → unknown).
      - Fees are every other numeric pricing field, with labels from a known map, falling back to the humanised key.
      - Coupon `state="applied"` only when `coupon_discount > 0`; otherwise `"suggested"`.
   7. Store `synced_snapshot`, `synced_items_hash` and `synced_to_pay_paise`. Transition → SYNCED.
   8. Cap: if `to_pay_paise > 100000`, set `cap.state="blocked"`. The confirmation is refused with `cart-cap-exceeded`. The UI offers "Remove items" or "Split into a second room".
6. **Coupons:**
   - `GET …/coupons?payment_method=` calls `fetch_food_coupons`.
   - Under COD, only coupons whose COD validity is explicitly true are recommended. Unknown validity is hidden under COD and counted in `hidden_for_cod`.
   - `best` is the applicable coupon with the highest returned discount. We never invent offers, and Student Rewards appear only as returned.
   - Removing a coupon equals a re-sync, because there is no remove tool.
7. **Payment options** come from one source, `get_payment_options(addressId)`:
   - `upi` is true iff `platforms.desktop.methods[]` is non-empty. We use the `generateUPIQR=true` bridge path; `intentApp` is not used in M1.
   - `cod` comes from the `cod` field.
8. **Cancel** after a sync best-effort flushes the host's cart.

## Alternatives
- **`get_food_cart` first, then warn only if non-empty.** It saves one call, but it needs a second confirmation round trip and still flushes. Flushing always is simpler and is what the live finding recommends.
- **`create_address` for Gate 1.** Rejected: it needs the host's phone number and is out of scope (live finding 7).
- **Trusting client prices.** Rejected: it breaks "every money figure equals the server value".
- **Supporting variants and addons in M1.** Deferred: the schema has two variant shapes and validation edge cases. This is low value for the demo.

## Consequences
- The fake MCP must implement stateful per-user carts with replacement semantics, flush, coupons (COD-valid, UPI-only, and suggested-with-zero), payment options with and without `platforms`, and one variant-required item.
- The 10-min menu cache means a member could add an item whose price changed. The sync shows Swiggy's figures, and the confirmation binds them, so the cap and the split use Swiggy's numbers.
- These are recorded in `docs/swiggy-dependencies.md`:
  - "₹1,000 cap is our policy" (not a Swiggy limit);
  - "shared cart";
  - "a campus pickup address that does not need the host's phone".
