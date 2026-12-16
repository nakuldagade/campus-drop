# ADR 0012: Placement safety (idempotency, double tap, check-then-retry)

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1 (food); the pattern is reused in M3

## Context
ADR 0006 fixed the policy that placement is never auto-retried and that ambiguous outcomes use check-then-retry. M1 must turn that into an exact algorithm.

Live findings that shape it:
- The food lookup is `get_food_orders(addressId, activeOnly=true, orderCount≤15)`, newest first, across all addresses.
- A UPI place returns PENDING_PAYMENT with the handles.
- Dineout and Scenes lookups need an `orderId`, so they cannot check without one.

The acceptance criterion: double-tapping "place" cannot create two orders.

## Decision

### Layers against duplicates
1. **UI:**
   - The button disables on the first tap.
   - One `Idempotency-Key` (UUID) per opened ConfirmSheet, reused for every tap and network retry from that sheet.
2. **HTTP idempotency** (M0 mechanism):
   - The same key and body replays the stored response.
   - A key still in progress returns 409 `idempotency-in-progress`.
   - A 202 "checking" response is stored as the completed response for that key; the client then polls `GET orders/{id}`.
3. **State guard:**
   - `select_for_update` on the room, with an expected status of AWAITING_CONFIRM.
   - A second request with a different key sees PLACING (409 `placement-in-progress`) or later (409 `already-placed`).
4. **Token:** single use (ADR 0011).
5. **DB:** a partial unique index allows one `is_current` order per room, and `swiggy_order_id` is unique.

### Placement algorithm (`drop/services/placement.py`)
1. **Transaction A:** verify and consume the token, move to PLACING, and create the `Order` (`seq = n+1`, `placement_outcome=sending`, `send_count=0`, `reconcile_until = now + 600 s`). Commit.
2. **Re-read the cart** (`get_food_cart`). Compare it with the binding:
   - A difference moves PLACING → CART_CHANGED; return 409 `cart-changed`.
   - An upstream failure moves PLACING → SYNCED (allowed only while `send_count == 0`); return the Swiggy error.
3. **Send:** set `send_count += 1` and `first_sent_at` (committed **before** the call), then call `place_food_order(addressId, paymentMethod="Cash"|"UPI", generateUPIQR=true for UPI)` with `retry_class="never"`.
4. **Classify** the outcome:
   - **Accepted:**
     - COD returns placed, which moves the room → PLACED.
     - UPI returns PENDING_PAYMENT with `orderId`, `paasId` and `cartId` (plus `lat`/`lng` if returned), which moves the room → PENDING_PAYMENT.
     - Store the handles, with `placement_outcome=accepted`.
   - **Definite rejection:** `SwiggyToolError` (isError / `success:false`), 4xx, 403, 419 or 429.
     - The room → FAILED, or → CART_CHANGED if the mapped message is cart-changed.
     - `placement_outcome=rejected`. Surface the mapped detail.
   - **Ambiguous:** timeout, transport failure, 5xx or -32603, or 401/-32001. The client raises `SwiggyUpstreamError` after refreshing, for the `never` class. Go to step 5.
5. **Check-then-retry**, within the same request:
   1. Sleep a uniform random 2–5 s.
   2. Call `get_food_orders(addressId, activeOnly=true, orderCount=10)`.
   3. **Match rule:** same restaurant (id if returned, else exact name), order time ≥ `first_sent_at − 60 s`, `swiggy_order_id` not already known in our DB, and total equal to the bound `to_pay` when the total is returned.
      - **Exactly one match:** adopt it (`placement_outcome=adopted`). The room → PLACED, or → PENDING_PAYMENT if the order looks payment-pending. Adopted UPI orders have no `paasId`, so the payment loop cannot run; show "Finish payment in the Swiggy app" and let tracking take over.
      - **Lookup succeeded with zero matches:** the order definitely does not exist. Re-send **once** (`send_count` becomes 2) and classify again. If the outcome is ambiguous a second time, go to step 6 with no further send.
      - **Lookup failed, or more than one match:** go to step 6.
6. **Unknown:** the room stays PLACING with `placement_outcome=ambiguous`. Return 202 "We're checking your order with Swiggy. Don't place it again."
   - **Reconciliation:** each `GET orders/{id}` (at most one lookup per 10 s per order) repeats step 5's lookup, **never** the send.
     - A match is adopted.
     - At `reconcile_until`, the room → FAILED with copy "We couldn't confirm this order. Check the Swiggy app before trying again."
   - A management command, `reconcile_placements`, also sweeps PLACING orders and can be run by cron.
7. **Never** re-send after the request that consumed the token has returned. A new attempt requires a new confirmation, which needs re-sync from FAILED (ADR 0010).

### Dineout and Scenes (M3)
- The same layers 1–5 apply.
- The lookup is `get_booking_status(orderId)` or `get_event_booking_status(orderId)`. It is possible **only if** the ambiguous response still yielded an `orderId`.
- Without one, there is no re-send: the status is `unknown` and the copy says "Check your bookings in the Swiggy app before trying again."
- This is listed in `docs/swiggy-dependencies.md` as "idempotency key on placement tools".

## Alternatives
- **Re-send on any 5xx.** Rejected by the non-negotiables.
- **Never re-send, always just look up.** It is safer but turns transient failures into manual retries. The single definite-absence re-send is what ADR 0006 allows.
- **Matching only by "newest active order".** Rejected: the host may have a personal order in flight.

## Consequences
- The match criteria are **to confirm against live**: `get_food_orders` field names for restaurant, time and total. The fake fixtures define them, and the wrapper parses them tolerantly. A missing field weakens the match; if restaurant or time is missing, the result is treated as inconclusive, which leads to unknown and then reconciliation.
- Fake scenarios are needed:
  - `place_timeout_created`: the server creates the order but returns 504.
  - `place_timeout_not_created`.
  - `place_lookup_fails`.
  - `place_rejected_min_order`.
- Concurrency test: two `place` calls with different keys produce one send.
- Worst-case request time: send (10 s) + 5 s + lookup + re-send (10 s) ≈ 30 s. That fits the ADR 0006 budget and is documented for Vercel limits (ADR 0008).
