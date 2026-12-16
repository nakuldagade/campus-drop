# M3 API contract and data model: C3 Fest Mode

- Status: agreed contract for M3 (2026-12-16). Extends the M0, M1 and M2 contracts; all conventions carry over.
- ADRs: 0020 (QR pass, Ed25519), 0021 (food-court pre-orders on drop rails), 0022 (Dineout and Scenes confirm-gated booking). Reused: 0011 (token), 0012 (placement safety), 0016 (payment loop), 0018 (pickup code).
- `/ops` (§6.5) is **M4**; it is not in this contract. M3 only makes pass counts and pre-order counts queryable.

## 1. Conventions added in M3
- **Fest data is ours.** Events, passes, vendors and pre-orders are **not** Swiggy data and carry no Swiggy badge.
  - Food-court screens carry the label "Fest food court. Not a Swiggy order. Pay the vendor at pickup."
- **"Around campus" data comes from Swiggy.** It carries `powered_by_swiggy: true`, and the badge sits next to results, slots, confirmation and booking status.
- **Location:** Dineout and Scenes tools need lat/lng. We always send **campus coordinates** (`Campus.latitude/longitude`), never the user's location. No browser geolocation.
- **Roles:** a new `RoleName.volunteer` (migration updates the check constraint). Pass verification accepts `volunteer`, `marshal` or `admin`.
- **M3 booking scope (ADR 0022):**
  - Dineout: **FREE deals only**. Paid deals are shown with "Book paid deals in the Swiggy app".
  - Scenes: `checkoutMode` FREE and UPI (prepaid), using the ADR 0016 payment loop. UNAVAILABLE is shown as not bookable. There is never COD.

## 2. Problem types added in M3

| Slug | Status | When | Extra fields |
|---|---|---|---|
| `event-not-found` | 404 | Unknown or inactive slug | |
| `registration-closed` | 409 | Outside the registration window | `opens_at`, `closes_at` |
| `passes-exhausted` | 409 | `passes_issued == pass_capacity` | |
| `vendor-closed` | 409 | Vendor inactive or item unavailable | `item_ids` |
| `slot-full` | 409 | Pickup slot at capacity | |
| `slot-closed` | 409 | Pre-order after slot cut-off (`starts_at − 15 min`) | |
| `preorder-limit` | 409 | 3 active pre-orders per user per event | |
| `dineout-slot-unavailable` | 409 | Slot or deal not found in a fresh `get_available_slots` | |
| `dineout-paid-deal-unsupported` | 422 | A non-free deal was chosen | |
| `scenes-checkout-unavailable` | 409 | `checkoutMode == UNAVAILABLE` | |
| `booking-in-progress` | 409 | A second book or order call while placing | `booking_id` |
| `already-booked` | 409 | Booking already confirmed or pending payment | `booking_id` |

M1 types reused: `confirmation-invalid`, `price-changed`, `payment-not-pending`, `pickup-code-invalid`, `pickup-attempts-exceeded`, `already-handed-over`, `precondition-required` and swiggy-*.

## 3. Endpoints

| # | Method and path | operationId | Auth | Idempotency | Rate limit |
|---|---|---|---|---|---|
| 1 | `GET fest/events/{slug}` | `fest_event_get` | auth | | 60/min/user |
| 2 | `POST fest/events/{slug}/pass` | `fest_pass_register` | auth | optional (naturally idempotent) | 10/h/user |
| 3 | `GET fest/passes/me` | `fest_passes_me` | auth | | 60/min/user |
| 4 | `POST fest/passes/verify` | `fest_pass_verify` | volunteer/marshal/admin | | 120/min/user |
| 5 | `GET fest/vendors` | `fest_vendors` | auth | | 60/min/user |
| 6 | `POST fest/preorders` | `fest_preorder_create` | auth | required | 10/h/user |
| 7 | `GET fest/preorders/me` *(addition)* | `fest_preorders_me` | auth | | 60/min/user |
| 8 | `GET scenes/nearby` | `scenes_nearby` | auth+swiggy | | 30/min/user |
| 9 | `GET scenes/events/{id}` *(addition)* | `scenes_event_get` | auth+swiggy | | 30/min/user |
| 10 | `POST scenes/cart` *(addition)* | `scenes_cart_create` | auth+swiggy | optional | 10/min/user |
| 11 | `POST scenes/confirmation` *(addition)* | `scenes_confirmation` | auth+swiggy | | 5/min/user |
| 12 | `POST scenes/order` *(addition)* | `scenes_order_place` | auth+swiggy | required | 5/min/user |
| 13 | `GET scenes/orders/{id}` *(addition)* | `scenes_order_get` | owner | | 60/min/user |
| 14 | `GET scenes/orders/{id}/payment-status` *(addition)* | `scenes_order_payment_status` | owner + swiggy | | 30/min/user |
| 15 | `GET dineout/search` | `dineout_search` | auth+swiggy | | 30/min/user |
| 16 | `GET dineout/{id}/slots` | `dineout_slots` | auth+swiggy | | 30/min/user |
| 17 | `POST dineout/confirmation` | `dineout_confirmation` | auth+swiggy | | 5/min/user |
| 18 | `POST dineout/book` | `dineout_book` | auth+swiggy | required | 5/min/user |
| 19 | `GET bookings/me` *(addition)* | `bookings_me` | auth | | 60/min/user |
| — | `GET marshal/queue?kind=fest_preorder&slot_id=` and `POST marshal/handover {kind:"fest_preorder", slot_id, code}` | (M1 ops, extended) | marshal | | as M1 |

Why the additions:
- **#7:** pre-order holders need to see their code again.
- **#9–14:** the prepaid Scenes path, which BUILD_PROMPT §6.4 requires to be confirm-gated (§8 lists only `scenes/nearby`).
- **#19:** booking status after placement.

### 1. `GET fest/events/{slug}`
- 200:
  ```ts
  { slug: string; name: string; campus: { code: string; name: string };
    starts_on: string; ends_on: string; venue: string;
    schedule: { id: UUID; starts_at: DateTime; ends_at: DateTime; title: string; location: string }[];
    registration: { open: boolean; opens_at: DateTime; closes_at: DateTime;
                    capacity: number; issued: number; remaining: number };
    my_pass: PassOut | null;
    verify_keys: { kid: string; alg: "Ed25519"; public_key_b64url: string }[];   // all active + retiring keys
    scenes_listing: { available: false; label: "Needs Swiggy integration";
                      detail: "Listing Trinity on Swiggy Scenes needs Swiggy's partner onboarding." } }
  ```

### 2. `POST fest/events/{slug}/pass`
- No body.
- Responses:
  - 201 `PassOut` when newly issued.
  - 200 `PassOut` when the user already has a pass. This makes the endpoint **idempotent by (event, user)**.
- Behaviour:
  - Requires a complete profile. The college-domain sign-in is the "verified student" check.
  - `select_for_update` on the event, checks the window and capacity, increments `passes_issued`, and creates the pass with a unique `short_code`.
- Errors: 404 `event-not-found`, 409 `registration-closed` / `passes-exhausted`, 422 `profile-incomplete`.

```ts
interface PassOut { id: UUID; event_slug: string; event_name: string;
  holder_name: string;                 // display name (shown on the pass; QR carries first name only)
  short_code: string;                  // "XXXX-XXXX" Crockford base32 (typed fallback; online check only)
  qr_payload: string;                  // "CDP1.<payload_b64url>.<sig_b64url>" (ADR 0020); rendered with qrcode.react
  valid_from: DateTime; valid_until: DateTime; issued_at: DateTime;
  checked_in_at: DateTime | null; revoked: boolean }
```

### 3. `GET fest/passes/me`
- 200: `{ passes: PassOut[] }`.

### 4. `POST fest/passes/verify`
- In: `{ token?: string; short_code?: string; check_in?: boolean /* default true */; scanned_at?: DateTime /* offline sync */ }`. Exactly one of `token` or `short_code`.
- 200 (always 200 for a verification outcome, so the scanner's UX stays simple):
  ```ts
  { valid: boolean;
    reason: "ok" | "already_checked_in" | "bad_signature" | "unknown_key" | "expired" | "not_yet_valid"
          | "wrong_event" | "revoked" | "not_found";
    holder_first_name: string | null; event_slug: string | null;
    checked_in_at: DateTime | null;   // first check-in time
    first_check_in: boolean }
  ```
- Behaviour:
  - Verifies the signature with the server keys, then the DB state (revoked, exists).
  - If `check_in`, sets `checked_in_at` once (with `checked_in_by`) and increments `check_in_count`.
  - `already_checked_in` has `valid: true`, so the volunteer decides at the gate.
- Errors: 403, 422 (both or neither field), 429.

### 5. `GET fest/vendors`
- Query: `event` (slug, default the active event).
- 200:
  ```ts
  { label: "Fest food court. Not a Swiggy order. Pay the vendor at pickup.";
    vendors: { id: UUID; name: string; description: string; is_open: boolean;
               items: { id: UUID; name: string; price_paise: number; is_veg: boolean; available: boolean }[] }[];
    slots: { id: UUID; starts_at: DateTime; ends_at: DateTime; cutoff_at: DateTime;
             pickup_point: PickupPointOut; remaining: number }[] }
  ```

### 6. `POST fest/preorders`
- Headers: `Idempotency-Key` (required).
- In: `{ vendor_id: UUID; slot_id: UUID; lines: { item_id: UUID; quantity: number /* 1..10 */ }[] /* 1..10 unique */ }`.
- 201:
  ```ts
  { id: UUID; vendor: { id: UUID; name: string };
    slot: { id: UUID; starts_at: DateTime; ends_at: DateTime; pickup_point: PickupPointOut };
    lines: { item_id: UUID; name: string; unit_price_paise: number; quantity: number; line_total_paise: number }[];
    total_paise: number;                  // ≤ 100000 (same cap as drops, our policy)
    status: "placed"; pickup_code: string /* 4 digits */; pay_note: string; label: string }
  ```
- Prices come from our DB (admin-set), never from the client.
- `select_for_update` on the slot (capacity), and on the user's active pre-orders count (limit 3).
- Errors: 404, 409 `vendor-closed` / `slot-full` / `slot-closed` / `preorder-limit` / `cart-cap-exceeded`, 422, 428.

### 7. `GET fest/preorders/me`
- 200: `{ preorders: (PreorderOut & { status: "placed" | "collected" | "cancelled"; collected_at: DateTime | null })[] }`.
- `pickup_code` is shown only while the status is `placed`.

### 8. `GET scenes/nearby`
- Query: `query?` (1–64, calls `search_events`, which returns at most 4) or `collection?` (calls `get_events_collection`). With neither, it calls `discover_events(lat, lng)`.
- 200:
  ```ts
  { source: "discover" | "search" | "collection";
    events: { id: string; title: string; category: string | null; venue_name: string | null;
              date_text: string | null; price_text: string | null }[];
    collections: { id: string; name: string }[];      // chips from discover
    powered_by_swiggy: true }
  ```
- There are no images.

### 9. `GET scenes/events/{id}`
- Calls `get_event_details`, then `list_event_shows` (next 30 days, 5-day windows as allowed).
- 200:
  ```ts
  { event: { id: string; title: string; venue_name: string | null; description: string | null };
    venue_id: string;
    shows: { show_id: string; show_time_ist: string /* display */; show_time: string /* show_time_unix verbatim, pass-through */;
             tickets: { ticket_id: string; name: string; price_paise: number; available: boolean }[] }[];
    powered_by_swiggy: true }
  ```

### 10. `POST scenes/cart`
- In: `{ event_id: string; venue_id: string; show_id: string; ticket_id: string; show_time: string; guest_count: number /* 1..10 */ }`.
- Calls `create_event_cart(venueId, showId, ticketId, showTime, guestCount, lat, lng)`.
- 201:
  ```ts
  { order_ref: UUID;                    // our ScenesOrder (status draft); cartKey stays server-side
    checkout_mode: "FREE" | "UPI" | "UNAVAILABLE"; amount_paise: number;
    summary: { event_title: string; show_time_ist: string; ticket_name: string; guest_count: number };
    payment_options: { upi: boolean } | null;   // get_payment_options(cartKey) when UPI
    powered_by_swiggy: true }
  ```
- UNAVAILABLE still returns 201 with `checkout_mode` set, so the UI shows "Not bookable here".

### 11. `POST scenes/confirmation`
- In: `{ order_ref: UUID; expected_amount_paise: number }`.
- Requires the draft status and a checkout mode of FREE or UPI. The amount must match the stored cart amount, otherwise 409 `price-changed`.
- 201: `{ confirmation_token: string; expires_at: DateTime; summary: {...as #10, amount_paise, payment_method: "FREE" | "UPI"} }`.
- The token purpose is `scenes_order` (ADR 0011).

### 12. `POST scenes/order`
- Headers: `Idempotency-Key` (required).
- In: `{ order_ref: UUID; confirmation_token: string }`.
- Behaviour: ADR 0012/0022.
  1. Lock the order, which must be in `draft`.
  2. Consume the token and move to `placing`.
  3. `place_event_order(cartKey, paymentMethod)`, **once**:
     - FREE echoes venueId, showId, ticketId, showTime, guestCount and lat/lng.
     - UPI uses `generateUPIQR=true`.
- Responses:
  - 201 FREE confirmed: `{ order_ref; status: "confirmed"; payment: null; message }`.
  - 202 UPI: `{ order_ref; status: "pending_payment"; payment: PaymentOut & { upi_qr_value: string | null } }`. When `isQrFlow` is true and `upiIntentUrl` is a `upi://` URI, `upi_qr_value` carries that URI for `qrcode.react`. `bridge_url` carries any https `*.swiggy.com` URL.
  - 202 unknown: `{ order_ref; status: "unknown"; message: "Check your bookings in the Swiggy app before trying again." }`.
- Errors: 409 `booking-in-progress` / `already-booked` / `confirmation-invalid` / `scenes-checkout-unavailable`, 422 `swiggy-tool-error`, 428, 429.

### 13. `GET scenes/orders/{id}`
- 200: `{ order_ref; status: ScenesStatus; event_title; show_time_ist; guest_count; amount_paise; payment: PaymentOut | null; powered_by_swiggy: true }`.
- `ScenesStatus = "draft" | "placing" | "pending_payment" | "confirmed" | "failed" | "cancelled" | "refund_initiated" | "unknown"`.
- In `unknown` with a stored `orderId`, at most one `get_event_booking_status` per 10 s reconciles it.

### 14. `GET scenes/orders/{id}/payment-status`
- ADR 0016 cadence: ≥ 5 s, a 5 min or `maxTimeToPollForInMs` cap, one upstream call per request.
- The upstream call is `check_payment_status(paasId, orderId)` on `/scenes` **if present in the user's `tools/list`**; otherwise `get_event_booking_status(orderId)`.
- No `confirm_order` on Scenes. At the cap, the result is `unresolved` with the Swiggy-app copy.
- 200: `{ order_ref; status; payment: PaymentOut }`.

### 15. `GET dineout/search`
- Query: `q` (single term, 1–40), `offset?`.
- Calls `search_restaurants_dineout(query, lat, lng, limit=20)`.
- 200:
  ```ts
  { restaurants: { id: string; name: string; cuisines: string[]; rating_text: string | null;
                   cost_for_two_text: string | null; distance_text: string | null; offers: string[] }[];
    next_offset: number | null; powered_by_swiggy: true }
  ```

### 16. `GET dineout/{id}/slots`
- Query: `date` (YYYY-MM-DD, today to today + 30). Calls `get_available_slots`, which returns 7 days per call.
- 200:
  ```ts
  { restaurant: { id: string; name: string };
    days: { date: string; slots: { slot_id: string; reservation_time: number /* epoch as returned */;
                                   display_time: string; group: string | null;
                                   deals: { item_id: string; title: string; is_free: boolean;
                                            booking_price_paise: number; bookable_here: boolean /* = is_free */ }[] }[] }[];
    paid_deal_note: "Paid deals can be booked in the Swiggy app."; powered_by_swiggy: true }
  ```

### 17. `POST dineout/confirmation`
- In: `{ restaurant_id: string; slot_id: string; item_id: string; reservation_time: number; guest_count: number /* 1..10 */ }`.
- Re-fetches `get_available_slots` for that date and verifies that the slot and deal exist with `is_free == true`.
- 201: `{ confirmation_token: string; expires_at: DateTime; booking_ref: UUID /* DineoutBooking draft */; summary: { restaurant_name: string; date: string; display_time: string; guest_count: number; deal_title: string; price_paise: 0 } }`.
- Errors: 409 `dineout-slot-unavailable`, 422 `dineout-paid-deal-unsupported`.

### 18. `POST dineout/book`
- Headers: `Idempotency-Key` (required).
- In: `{ booking_ref: UUID; confirmation_token: string }`.
- Behaviour:
  1. Lock the booking, which must be in `draft`.
  2. Consume the token and move to `placing`.
  3. `book_table(restaurantId, slotId, itemId, reservationTime, guestCount, lat, lng)` **once**; FREE deals are one step and take no payment args.
  4. Then `get_booking_status(orderId)` once if an `orderId` was returned.
- Responses:
  - 201: `{ booking_ref; status: "confirmed"; restaurant_name; display_time; guest_count; message: "Table booked. Show your booking in the Swiggy app at the restaurant."; powered_by_swiggy: true }`.
  - 202 unknown: status `unknown` with the Swiggy-app copy.
- Errors: 409 `booking-in-progress` / `already-booked` / `confirmation-invalid`, 422 `swiggy-tool-error`, 428, 429.

### 19. `GET bookings/me`
- 200: `{ dineout: { booking_ref; status; restaurant_name; date; display_time; guest_count }[]; scenes: { order_ref; status; event_title; show_time_ist; guest_count; amount_paise }[] }`.

## 4. Data model (fest app; core role change)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **core.RoleName** | + `volunteer` | Check constraint updated |
| **FestEvent** | `id`; `slug` Slug(40); `name` Char(120); `campus` FK CASCADE; `starts_on` Date; `ends_on` Date; `venue` Char(200); `registration_opens_at`; `registration_closes_at`; `pass_capacity` PositiveInt; `passes_issued` PositiveInt default 0; `is_active` bool; `created_at`; `updated_at` | Unique `slug`; Check `ends_on >= starts_on`; Check `passes_issued <= pass_capacity`; Check `registration_closes_at > registration_opens_at` |
| **FestScheduleItem** | `id`; `event` FK CASCADE; `starts_at`; `ends_at`; `title` Char(120); `location` Char(120); `sort_order` SmallInt | Check `ends_at > starts_at`; Index `(event, starts_at)` |
| **FestPass** | `id`; `event` FK CASCADE; `user` FK User CASCADE; `short_code` Char(8); `kid` Char(16); `issued_at`; `valid_from`; `valid_until`; `revoked_at` null; `checked_in_at` null; `checked_in_by` FK User null SET_NULL; `check_in_count` PositiveSmallInt default 0; `created_at` | Unique `(event, user)` (**idempotency guard**); Unique `(event, short_code)`; Check `valid_until > valid_from`; Index `(event, checked_in_at)`. The token is **not stored**: Ed25519 is deterministic, so it is re-signed from the row (ADR 0020) |
| **FoodCourtVendor** | `id`; `event` FK CASCADE; `name` Char(80); `description` Char(200); `pickup_point` FK campus.PickupPoint PROTECT; `is_active` bool; `created_at`; `updated_at` | Unique `(event, name)` |
| **FoodCourtItem** | `id`; `vendor` FK CASCADE; `name` Char(120); `price_paise` PositiveInt; `is_veg` bool; `is_available` bool | Unique `(vendor, name)`; Check `price_paise BETWEEN 100 AND 100000` |
| **FestPickupSlot** | `id`; `event` FK CASCADE; `pickup_point` FK PROTECT; `starts_at`; `ends_at`; `capacity` PositiveSmallInt; `booked` PositiveSmallInt default 0 | Check `ends_at > starts_at`; Check `booked <= capacity`; Index `(event, starts_at)` |
| **FestPreorder** | `id`; `user` FK CASCADE; `vendor` FK PROTECT; `slot` FK PROTECT; `status` `placed`/`collected`/`cancelled`; `total_paise` PositiveInt; `pickup_code_hash` Char(64); `pickup_code_ct` Binary; `collected_at` null; `collected_by` FK User null SET_NULL; `created_at`; `updated_at` | Check `total_paise <= 100000`; Check status in choices; Partial unique `(slot, pickup_code_hash)` WHERE `status='placed'`; Index `(user, status)`, `(slot, status)`, `(status, created_at)` |
| **FestPreorderLine** | `id`; `preorder` FK CASCADE; `item` FK PROTECT; `name` Char(120); `unit_price_paise` PositiveInt; `quantity` PositiveSmallInt | Check `quantity BETWEEN 1 AND 10`; Unique `(preorder, item)` |
| **DineoutBooking** | `id`; `user` FK CASCADE; `restaurant_id` Char(64); `restaurant_name` Char(200); `slot_id` Char(64); `item_id` Char(96); `reservation_time` BigInt; `display_time` Char(32); `booking_date` Date; `guest_count` PositiveSmallInt; `status` `draft`/`placing`/`confirmed`/`failed`/`cancelled`/`unknown`; `swiggy_order_id` Char(64) blank; `send_count` PositiveSmallInt default 0; `sent_at` null; `created_at`; `updated_at`; `expires_at` (`booking_date + 30 d`) | Check `guest_count BETWEEN 1 AND 20`; Check `send_count <= 1`; Check status in choices; Partial unique `(swiggy_order_id)` WHERE `<> ''`; Partial unique `(user, restaurant_id, reservation_time)` WHERE `status IN ('placing','confirmed')`; Index `(user, created_at)`, `(expires_at)` |
| **ScenesOrder** | `id`; `user` FK CASCADE; `event_id` Char(64); `event_title` Char(200); `venue_id` Char(64); `show_id` Char(64); `ticket_id` Char(64); `show_time` Char(32) (verbatim `show_time_unix`); `show_time_ist` Char(40); `guest_count` PositiveSmallInt; `cart_key` Char(256) (wiped at terminal); `checkout_mode` `FREE`/`UPI`/`UNAVAILABLE`; `amount_paise` PositiveInt; `status` (ScenesStatus); `send_count`; `swiggy_order_id` blank; `paas_id` blank; `payment_state`; `payment_deadline_at` null; `last_payment_check_at` null; `bridge_url` Text blank; `upi_qr_value` Text blank (wiped at terminal); `created_at`; `updated_at`; `expires_at` (`created_at + 30 d`) | Check `guest_count BETWEEN 1 AND 20`; Check `send_count <= 1`; Check `checkout_mode <> 'UNAVAILABLE' OR status IN ('draft','cancelled')`; Partial unique `(swiggy_order_id)` WHERE `<> ''`; Index `(user, created_at)`, `(payment_state, payment_deadline_at)`, `(expires_at)` |

`send_count <= 1` for Dineout and Scenes: there is no check-then-retry re-send without an `orderId` (ADR 0012/0022).

**Retention (`purge_expired`):**
- Dineout and Scenes rows at `expires_at`.
- Pre-orders and passes: 90 days after the event's `ends_on`.
- Pickup ciphertexts 24 h after collection.

**`me/export`** adds passes (no token), pre-orders, and Dineout and Scenes bookings.

**`seed_demo`** adds:
- Trinity 2027 (`trinity-2027`, 17–19 Mar 2027, capacity 1000), with a demo schedule.
- 4 fictional vendors with items.
- Slots every 30 min, 12:00–20:00 each fest day.
- A demo volunteer user.

## 5. Settings and env (M3)
- `FEST_PASS_SIGNING_KEYS="kid1:<b64url 32-byte Ed25519 seed>,kid0:<…>"`. The first is active; the rest verify only. Generated by `manage.py fest_keygen`, which prints to stdout and never logs. Prod refuses to boot without it.
- `FEST_PASS_VALID_GRACE_HOURS=6`: valid from `starts_on 00:00 IST − grace` to `ends_on 23:59 IST + grace`.
- `FEST_PREORDER_SLOT_CUTOFF_MIN=15`
- `FEST_MAX_ACTIVE_PREORDERS=3`
- `DINEOUT_MAX_GUESTS=10`
- `SCENES_MAX_GUESTS=10`

## 6. Non-negotiables check (M3)

| Rule | How M3 satisfies it |
|---|---|
| Backend-only external calls | Dineout and Scenes go through `swiggy/tools/dineout.py` and `scenes.py`. The scanner verifies offline with a **public** key only; the private key lives only in server env |
| Confirmation tokens | `book_table` and `place_event_order` require tokens (`dineout_book`, `scenes_order`) bound to slot, deal, guests and amount, or cart, show, ticket and amount (ADR 0011/0022) |
| No blind retry | Both are `retry_class="never"`, sent once (`send_count <= 1`). Ambiguous outcomes are looked up by `orderId` if one is known; otherwise status is `unknown` with Swiggy-app copy |
| Swiggy limits | Scenes is prepaid only (FREE or UPI, never COD). The payment loop polls at ≥ 5 s. Guests are limited to ≤ 10 (our UX limit within Swiggy's 20). We never ask for a UPI ID |
| DPDP | QR payload carries a pass id, first name and validity, with no email. Campus coordinates instead of user location. Booking rows minimal, with expiry. Fest data has its own retention |
| Brand | Badge next to Scenes and Dineout results, slots, confirmation and status. The food court is labelled "Not a Swiggy order". "List Trinity on Scenes" is labelled "Needs Swiggy integration" |
| Swiggy-internal | Scenes listing of Trinity, idempotency keys on booking tools, and campus food-court vendors on Swiggy are all in `docs/swiggy-dependencies.md` |
