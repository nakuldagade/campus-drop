# ADR 0011: Signed, single-use confirmation token

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1 (food); reused in M3 (Dineout, Scenes)

## Context
Swiggy requires explicit user confirmation of the exact items and total before any order, booking or ticket (BUILD_PROMPT §2.2). The token must:
- tie the user's tap to what they saw;
- expire;
- be impossible to replay.

The host's Swiggy cart can change between confirmation and placement:
- another device or the Swiggy app;
- a coupon expiry;
- a price change.

## Decision
1. **Format:** `cdt1.<payload_b64url>.<sig_b64url>`.
   - `sig = HMAC-SHA256(CONFIRMATION_TOKEN_SECRET, "cdt1." + payload_b64url)`.
   - It is compared with `hmac.compare_digest`.
   - The payload is compact JSON with sorted keys.
   - Code lives in `core/services/confirmation.py`, with `issue(purpose, subject_id, user, binding) -> (token, expires_at)` and `verify_and_consume(token, purpose, subject_id, user, binding_now) -> None`.
2. **Payload:**
   - `jti` (uuid; the `ConfirmationToken` row id)
   - `pur` (`food_place` | `dineout_book` | `scenes_order`)
   - `sub` (room or booking id)
   - `uid` (user id)
   - `iat`
   - `exp` (`iat + 300`)
   - `bh` (binding hash)
3. **Binding** (`bh = sha256(canonical JSON)`):
   - **food_place:**
     - `room_version`
     - `items_hash`: sha256 of the sorted `[menu_item_id, quantity, subtotal_paise]` from a **fresh** `get_food_cart`
     - `to_pay_paise`
     - `payment_method`
     - `coupon_code`
     - `restaurant_id`
     - `address_id`
   - **dineout_book:** `restaurant_id`, `slot_id`, `item_id`, `reservation_time`, `guest_count`, `is_free=true` and `booking_price_paise=0`.
   - **scenes_order:** our `ScenesOrder.id`, `sha256(cartKey)`, `show_id`, `ticket_id`, `show_time`, `guest_count`, `amount_paise` and `checkout_mode`.
4. **Single use and supersession** (DB row `core.ConfirmationToken`):
   - Issuing a token for a subject sets `superseded_at` on earlier live tokens.
   - Consumption is a conditional `UPDATE … SET consumed_at=now WHERE id=:jti AND consumed_at IS NULL AND superseded_at IS NULL AND expires_at > now`. A row count of 0 maps to `reason = used | superseded | expired`.
   - Consumption happens inside the transaction that moves the subject to its placing state.
5. **Verification order at place time:**
   1. Signature.
   2. Purpose, subject and user.
   3. Expiry.
   4. Recompute the binding from **current DB state**: `room.version`, the synced hash and `to_pay`, method and coupon. A mismatch gives `confirmation-invalid` with reason `mismatch`.
   5. Consume and transition.
   6. **After commit**, re-read the Swiggy cart (`get_food_cart`) and compare `items_hash` and `to_pay` with the binding. A difference moves the room to CART_CHANGED (no placement), which returns 409 `cart-changed`.
6. **Confirmation request binds what the user saw.**
   - The client sends `expected_to_pay_paise` and `expected_version` with `POST …/confirmation`.
   - The server issues only if a fresh `get_food_cart` agrees with them. Otherwise it returns 409 `price-changed` with the new figures, and the UI re-renders the ConfirmSheet.
7. **Hygiene:**
   - The token is never logged; the structlog redaction already drops keys matching `token`.
   - It is never stored client-side beyond the open ConfirmSheet.
   - The DB stores only `binding_hash`, never the token string.

## Alternatives
- **Django `signing.TimestampSigner`.** It is viable, but it lacks a jti and single-use semantics, which we would add anyway. A custom compact format keeps one implementation shared with Dineout and Scenes.
- **Stateless only (no DB row).** Rejected: it cannot enforce single use or supersession.
- **A server-side "confirmed" flag without a token.** Rejected: the spec requires a signed token, and the token makes the client's intent explicit and auditable.
- **A 10-minute expiry.** Rejected: 5 minutes is the skill's figure and limits stale prices.

## Consequences
- The unit tests cover:
  - signature tamper;
  - expiry (freezegun);
  - cross-room, cross-user and cross-purpose use;
  - binding mismatch for each field;
  - double consumption;
  - supersession on coupon change.
- Hypothesis tests that any single-field change in the binding changes `bh`.
- The token costs one extra `get_food_cart` at confirmation and one at placement. That is deliberate.
- Rotation of `CONFIRMATION_TOKEN_SECRET` invalidates outstanding tokens. That is acceptable, given a 5-minute TTL.
