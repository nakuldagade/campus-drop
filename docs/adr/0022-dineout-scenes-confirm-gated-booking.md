# ADR 0022: Dineout and Scenes confirm-gated booking scope

- Status: Accepted
- Date: 2026-12-16
- Milestone: M3

## Context
BUILD_PROMPT §6.4:
- "Around campus" shows live Scenes events and Dineout restaurants with slots.
- `book_table` and `place_event_order` require the confirmation-token flow.
- Scenes is prepaid only.
- AC: Dineout booking requires a confirm step.

Live contract (`docs/swiggy-live-tools-2026-12-16.md`):
- **Dineout:**
  - A FREE deal books in one step (`book_table` without payment).
  - A PAID deal needs `create_cart(DEAL_TICKET_PURCHASE)` → `get_payment_options` → `book_table(UPI)` → PENDING_PAYMENT.
  - `get_booking_status(orderId)`.
- **Scenes:**
  - `create_event_cart` returns `checkoutMode` FREE, UPI or UNAVAILABLE, plus a `cartKey`.
  - `get_payment_options(cartKey)`.
  - `place_event_order(cartKey, FREE|UPI)` returns `paasId`, `orderId`, `upiIntentUrl`, `isQrFlow` and `maxTimeToPollForInMs`.
  - `get_event_booking_status(orderId)`.
  - Never COD.
- All three placement tools are human-only in live mode, and never blindly retried.

Constraint: M3 is a one-day milestone.

## Decision
1. **Supported in M3:**
   - **Dineout FREE deals only.**
     - Paid deals are listed with price and `bookable_here=false`, plus the note "Paid deals can be booked in the Swiggy app".
     - This avoids a second payment state machine for Dineout in a one-day milestone. The ADR 0016 loop is generic enough to add paid Dineout later (needs `confirm_order` with `paasId` for Dineout).
   - **Scenes FREE and UPI-prepaid.**
     - Uses the ADR 0016 cadence: ≥ 5 s, cap `min(300 s, maxTimeToPollForInMs)`, one upstream call per request.
     - Upstream status: `check_payment_status` on `/scenes` if present in that user's `tools/list`; otherwise `get_event_booking_status`.
     - There is no `confirm_order` for Scenes (not listed for that server). At the cap, the result is `unresolved` with Swiggy-app copy.
   - UNAVAILABLE is shown as "Not bookable here".
2. **Two-step server flow, both confirm-gated** (ADR 0011):
   - **Dineout:**
     1. `POST dineout/confirmation` re-fetches `get_available_slots` and verifies that the slot and deal exist with `is_free`.
     2. It creates a `DineoutBooking(draft)` and returns a `dineout_book` token bound to restaurant, slot, item, reservation time, guests and price 0.
     3. `POST dineout/book` consumes the token, then calls `book_table` once.
   - **Scenes:**
     1. `POST scenes/cart` calls `create_event_cart` and stores the `cartKey` server-side (`ScenesOrder(draft)`).
     2. `POST scenes/confirmation` checks `expected_amount_paise` and issues a `scenes_order` token bound to the cartKey hash, show, ticket, show time, guests, amount and mode.
     3. `POST scenes/order` consumes the token, then calls `place_event_order` once.
3. **Placement safety** (ADR 0012 layers):
   - `Idempotency-Key` required; row lock with `draft → placing`; single-use token; `send_count <= 1`.
   - Ambiguous outcome:
     - If an `orderId` came back, poll the status tool (at most once per 10 s) to resolve.
     - Otherwise go to `unknown` with "Check your bookings in the Swiggy app before trying again."
   - **No re-send**: the lookup needs the `orderId`.
4. **Location:** campus coordinates only (`Campus.latitude/longitude`); no user geolocation.
5. **Live-mode rule:** `book_table` and `place_event_order` are human-only in live mode. Claude stops and asks before any live call. CI is fake only.
6. **UPI display for Scenes:**
   - When `isQrFlow` is true and `upiIntentUrl` is a `upi://` URI, the backend returns it as `upi_qr_value`, and the UI renders it with `qrcode.react` beside "Scan with any UPI app".
   - An https `*.swiggy.com` URL is returned as `bridge_url`.
   - We never ask for a UPI ID.

## Alternatives
- **Support paid Dineout deals in M3.** Deferred: an extra cart and payment path in a one-day milestone, with the demo value coming from the confirm-gated free booking.
- **Scenes FREE only.** Rejected: most real events are paid, and BUILD_PROMPT names Scenes as prepaid. The payment loop already exists from M1.
- **Re-send on an ambiguous outcome after a lookup by time window.** Rejected: there is no list tool for Dineout or Scenes bookings without an `orderId`, so we cannot prove absence.

## Consequences
- Fake MCP adds Dineout and Scenes domains:
  - fictional restaurants with free and paid deals;
  - events with FREE, UPI and UNAVAILABLE shows;
  - scenarios `book_timeout_with_order_id`, `book_timeout_no_order_id`, `scenes_upi_pending_then_paid`, `scenes_upi_failed`.
- The fixtures `tools_dineout.json` and `tools_scenes.json` are re-recorded from the live contract.
- `docs/swiggy-dependencies.md` gains "Idempotency key or client reference on `book_table` and `place_event_order`", so ambiguous outcomes can be checked without an `orderId`.
