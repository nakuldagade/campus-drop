# M1 API contract and data model: C1 Campus Drop

- Status: agreed contract for M1 (2026-12-16). Backend, swiggy-integration and frontend build against it in parallel.
- Extends `docs/api-contract-m0.md`. Every M0 convention applies unchanged: JSON snake_case, UUID ids, RFC 3339 UTC timestamps, `"HH:MM"` campus-local times, session cookie + CSRF, `X-Request-ID`, `Cache-Control: no-store` on Swiggy-derived and personal responses, problem+json.
- Live Swiggy tool contract: `docs/swiggy-live-tools-2026-12-16.md` (wins over skills and kit).
- ADRs: 0010 (state machine), 0011 (confirmation token), 0012 (placement safety), 0013 (drop windows and cut-off lock), 0014 (room polling), 0015 (room sync to host cart), 0016 (payment loop), 0017 (split), 0018 (pickup code).

## 1. Conventions added in M1

### Money
- Every money field ends in `_paise` and is an integer. Signed integers appear only where named `*_signed_paise`.
- Swiggy amounts are converted once, in `swiggy/tools/money.py::to_paise()`, using `Decimal(str(value)) * 100`. A non-integral result raises `SwiggyClientError`. Which unit each Swiggy field uses is **to confirm against live**; the fake sends rupees so that the conversion path is exercised.
- The UI never computes `to_pay`, fees or shares. It renders server values with `Intl.NumberFormat('en-IN')`.

### Room code
- `code` is 6 characters of Crockford base32 without I, L, O or U: `^[0-9A-HJKMNP-TV-Z]{6}$`. Input is upper-cased and trimmed before it is matched.
- It is generated with `secrets` and is unique. The invite path is `/r/{code}`.

### Role shorthands
- **auth**: signed in.
- **auth+swiggy**: signed in with an active Swiggy connection, otherwise 409 `swiggy-not-connected`.
- **member**: a `RoomMember` of the room, otherwise 403 `not-room-member`.
- **host**: the room's host, otherwise 403 `host-only`.
- **marshal**: has `Role(marshal)` or `Role(admin)`, otherwise 403 `forbidden`.

### Concurrency
- Every room mutation runs in one service, `drop/services/state.py`, using `select_for_update()` on the room row and an expected-status check (ADR 0010).
- Every room mutation increments `version`.
- `PUT rooms/{code}/lines` requires `If-Match: "<version>"` (the quotes are optional).

### Idempotency
These endpoints **require** `Idempotency-Key`; it uses the M0 mechanism (`core/services/idempotency.py`):
- `POST rooms`
- `POST rooms/{code}/place`

These endpoints accept the header optionally:
- `POST rooms/{code}/confirmation`
- `POST rooms/{code}/join`

A missing required key returns 428 `precondition-required`.

### Swiggy-derived responses
- Each one carries the `powered_by_swiggy: true` hint, so the UI places the badge next to the data.
- Values such as ratings, ETA text and fee labels are passed through as strings exactly as returned. They are never recomputed or invented.

## 2. Problem types added in M1

| Slug | Status | When | Extra fields |
|---|---|---|---|
| `not-room-member` | 403 | Caller is not in the room | |
| `host-only` | 403 | Host-only action | |
| `profile-incomplete` | 422 | `display_name` or `section` missing | |
| `precondition-required` | 428 | Missing `If-Match` or required `Idempotency-Key` | |
| `version-conflict` | 412 | `If-Match` differs from the room version | `version` |
| `drop-not-open` | 409 | The drop is past cut-off, cancelled, or not on the caller's campus | `phase` |
| `already-hosting-in-drop` | 409 | The host already has a non-cancelled room in this drop | `room_code` |
| `host-cart-busy` | 409 | Another room of this host holds their Swiggy cart (SYNCED…PENDING_PAYMENT) | `room_code` |
| `restaurant-not-open` | 409 | `availabilityStatus` is not OPEN at create or sync | |
| `restaurant-out-of-radius` | 422 | `distanceKm` is beyond `Campus.restaurant_radius_m` | |
| `address-not-found` | 422 | The `address_id` is not in the host's `get_addresses` | |
| `menu-item-unavailable` | 422 | The item is not on the menu, out of stock, or needs customisation (ADR 0015) | `menu_item_ids` |
| `room-state-conflict` | 409 | The transition is not allowed from the current status | `current_status`, `version` |
| `room-empty` | 409 | Lock or sync with no lines | |
| `cart-cap-exceeded` | 409 | Estimate or `to_pay` above ₹1,000 (100000 paise) | `cap_paise`, `total_paise`, `split_suggested` |
| `cart-replace-ack-required` | 422 | The host did not acknowledge that their Swiggy cart will be replaced | |
| `swiggy-cart-mismatch` | 409 | After sync, the Swiggy cart lacks or changed items | `missing_menu_item_ids`, `changed_menu_item_ids` |
| `price-changed` | 409 | `expected_to_pay_paise` or `expected_version` differs from a fresh `get_food_cart` | `synced_cart` |
| `payment-method-unavailable` | 409 | The method is absent from `get_payment_options` | |
| `confirmation-invalid` | 409 | Token signature, expiry, single use, supersession or binding failed | `reason`: `invalid` \| `expired` \| `used` \| `superseded` \| `mismatch` |
| `cart-changed` | 409 | The pre-place cart re-read differs from the token; the room moves to CART_CHANGED | |
| `placement-in-progress` | 409 | The room is PLACING (double tap with a new key) | `order_id` |
| `already-placed` | 409 | The room is PENDING_PAYMENT or later | `order_id` |
| `payment-not-pending` | 409 | Payment-status poll on an order that is not paying by UPI or is already terminal | |
| `split-not-ready` | 409 | Split requested before PLACED | |
| `pickup-code-invalid` | 400 | No active order in the drop matches the code | `attempts_remaining` |
| `pickup-attempts-exceeded` | 429 | 10 failures per marshal per drop in 10 min | `retry_after_seconds` |
| `already-handed-over` | 409 | The code matched an order already handed over | `handed_over_at` |

The M0 Swiggy problem types still apply: `swiggy-not-connected`, `swiggy-reauth-required`, `swiggy-tool-error` (with mapped `detail` for closed restaurant, minimum order and coupon-needs-online-payment), `swiggy-upstream-error`, `swiggy-timeout`, `swiggy-rate-limited` and `swiggy-tool-unavailable`.

## 3. Shared schemas

```ts
type RoomStatus =
  | "DRAFT" | "LOCKED" | "SYNCED" | "AWAITING_CONFIRM" | "PLACING"
  | "PENDING_PAYMENT" | "PLACED" | "TRACKING" | "AT_POINT" | "HANDED_OVER"
  | "CART_CHANGED" | "FAILED" | "CANCELLED";
type PaymentMethod = "COD" | "UPI";          // mapped to Swiggy "Cash" | "UPI" in the wrapper only
type DropPhase = "open" | "locked" | "delivering" | "closed" | "cancelled";
// open: now < cutoff_at; locked: cutoff_at <= now < delivery_target;
// delivering: delivery_target <= now < delivery_target + 60 min; closed: later; cancelled: admin

interface PickupPointOut { id: UUID; name: string; gate_number: number }
interface DropSummary {
  id: UUID; date: string /* YYYY-MM-DD, campus tz */; break_start: string /* HH:MM */;
  delivery_target: DateTime; cutoff_at: DateTime; phase: DropPhase;
  sections: { id: UUID; code: string; name: string; is_demo: boolean }[];
  pickup_point: PickupPointOut;
  open_room_count: number;     // rooms in DRAFT..PLACING in this drop (pooling signal)
  placed_order_count: number;  // rooms in PLACED..HANDED_OVER in this drop
  batching: { available: false; label: "Requires Swiggy dispatch integration" };
}

interface MenuItemOut {
  id: string; name: string; description: string | null;
  price_paise: number; is_veg: boolean | null; in_stock: boolean;
  customisable: boolean;             // has variations/variantsV2/addons
  orderable: boolean;                // in_stock && !requires_customisation (ADR 0015)
  default_variation_text?: string | null; // names of the default choices (section 8, point 5)
}

interface SyncedCartOut {
  synced_at: DateTime;
  items: { menu_item_id: string; name: string; quantity: number; subtotal_paise: number }[];
  pricing: {
    item_total_paise: number;
    item_total_basis: "post_discount" | "pre_discount" | "unknown"; // from item_total_strike_off true|false|absent
    fees: { key: string; label: string; amount_paise: number }[];     // every other numeric pricing field, as returned
    to_pay_paise: number;                                             // Swiggy's to_pay; never recomputed
  };
  coupon: { code: string; title: string | null; discount_paise: number;
            state: "applied" | "suggested" } | null;  // suggested = coupon_applied with coupon_discount 0: never shown as applied
  cap: { cap_paise: 100000; state: "ok" | "warn" | "blocked" };
  powered_by_swiggy: true;
}

interface RoomMemberOut { member_id: UUID; display_name: string; is_host: boolean;
                          items_subtotal_paise: number; line_count: number }
interface CartLineOut { member_id: UUID; menu_item_id: string; name: string; is_veg: boolean | null;
                        unit_price_paise: number; quantity: number; line_total_paise: number }

interface RoomState {
  id: UUID; code: string; invite_path: string; version: number; status: RoomStatus;
  drop: DropSummary; seconds_to_cutoff: number;          // clamped at 0
  restaurant: { id: string; name: string };
  host: { member_id: UUID | null; display_name: string };  // "Deleted user" if host account removed
  me: { member_id: UUID; is_host: boolean };
  members: RoomMemberOut[]; lines: CartLineOut[];
  estimate: { items_total_paise: number; cap_paise: 100000;
              cap_ratio_bp: number;               // basis points, 8000 = 80 %
              cap_state: "ok" | "warn" | "blocked"; // warn >= 8000 bp, blocked > 10000 bp
              basis: "menu_prices" };             // pre-sync estimate; fees added at sync
  synced_cart: SyncedCartOut | null;              // null before first successful sync
  payment_method: PaymentMethod | null;
  current_order_id: UUID | null;
  split_from_code: string | null;
  cart_replace_notice: string;  // "Syncing replaces everything in your Swiggy cart."
  updated_at: DateTime;
}

interface RoomPreview { code: string; status: RoomStatus; restaurant: { id: string; name: string };
                        host_display_name: string; member_count: number; drop: DropSummary;
                        joinable: boolean }           // DRAFT && phase == open

interface PaymentOut {
  state: "pending" | "paid" | "failed" | "cancelled" | "refund_initiated" | "cart_changed" | "unresolved";
  bridge_url: string | null;          // https *.swiggy.com in live, fake base in fake mode; else null
  next_poll_after_ms: number | null;  // >= 5000; null when terminal or unresolved
  deadline_at: DateTime | null;       // placed_at + 5 min
  message: string;                    // fixed copy per state (ADR 0016)
}
```

## 4. Endpoints

| # | Method and path | operationId | Auth | Idempotency | Rate limit |
|---|---|---|---|---|---|
| 1 | `GET campus/today` | `campus_today` | auth | | 60/min/user |
| 2 | `GET drops/{id}` | `drop_get` | auth | | 60/min/user |
| 3 | `GET swiggy/addresses` *(addition)* | `swiggy_addresses` | auth+swiggy | | 20/min/user |
| 4 | `GET restaurants` | `restaurants_search` | auth+swiggy | | 30/min/user |
| 5 | `GET restaurants/{id}/menu` | `restaurant_menu` | auth+swiggy | | 60/min/user |
| 6 | `GET menu/search` | `menu_search` | auth+swiggy | | 30/min/user |
| 7 | `POST rooms` | `room_create` | auth+swiggy | required | 10/h/user |
| 8 | `GET rooms/mine` *(addition)* | `rooms_mine` | auth | | 60/min/user |
| 9 | `GET rooms/{code}` | `room_get` | auth | | 60/min/user |
| 10 | `POST rooms/{code}/join` | `room_join` | auth | optional | 30/h/user |
| 11 | `GET rooms/{code}/menu` *(addition)* | `room_menu` | member | | 60/min/user |
| 12 | `PUT rooms/{code}/lines` | `room_lines_put` | member | If-Match | 60/min/user |
| 13 | `GET rooms/{code}/state` | `room_state` | member | | 90/min/user |
| 14 | `POST rooms/{code}/lock` | `room_lock` | host | | 10/min/user |
| 15 | `POST rooms/{code}/sync` | `room_sync` | host + swiggy | | 6/min/user |
| 16 | `GET rooms/{code}/coupons` | `room_coupons` | host + swiggy | | 10/min/user |
| 17 | `POST rooms/{code}/coupon` | `room_coupon_apply` | host + swiggy | | 10/min/user |
| 18 | `GET rooms/{code}/payment-options` | `room_payment_options` | host + swiggy | | 10/min/user |
| 19 | `POST rooms/{code}/confirmation` | `room_confirmation` | host + swiggy | optional | 5/min/user |
| 20 | `POST rooms/{code}/place` | `room_place` | host + swiggy | required | 5/min/user |
| 21 | `POST rooms/{code}/cancel` *(addition)* | `room_cancel` | host | | 10/min/user |
| 22 | `GET orders/{id}` | `order_get` | member | | 60/min/user |
| 23 | `GET orders/{id}/payment-status` | `order_payment_status` | host + swiggy | | 30/min/user |
| 24 | `GET orders/{id}/track` | `order_track` | member | | 12/min/user |
| 25 | `GET orders/{id}/split` | `order_split` | member | | 60/min/user |
| 26 | `POST orders/{id}/split/{memberId}/mark-paid` | `order_split_mark_paid` | member (self) or host | | 30/min/user |
| 27 | `PUT orders/{id}/split/host-vpa` *(addition)* | `order_split_host_vpa` | host | | 10/min/user |
| 28 | `GET marshal/queue` | `marshal_queue` | marshal | | 60/min/user |
| 29 | `POST marshal/handover` | `marshal_handover` | marshal | | 30/min/user + attempt limit |

Additions are justified as follows:
- **#3:** the host must pick a saved campus address; we never call `create_address`.
- **#8:** the Drop tab lists my rooms.
- **#11:** members without Swiggy browse the menu through the host's token, for the room's immediate task.
- **#21:** the CANCELLED side exit needs an action.
- **#27:** the optional host VPA for UPI deep links.

### 1. `GET campus/today`
- Query: `date?` (YYYY-MM-DD, **DEBUG only**; ignored otherwise).
- 200:
  ```ts
  { date: string; now: DateTime; campus: { id: UUID; code: string; name: string } | null;
    section: SectionSummary | null; my_drop: DropSummary | null; drops: DropSummary[];
    has_breaks_today: boolean }
  ```
- Behaviour:
  - Calls `campus/services/drops.py::ensure_windows(campus, date)`, which is idempotent (ADR 0013).
  - `my_drop` follows the section's break slot for the weekday, through `merged_into`.
  - `drops` is every non-merged window of the campus today, sorted by `delivery_target`.
  - A user with no section gets `campus=null`, `my_drop=null` and `drops=[]`.
- Errors: 401, 429.

### 2. `GET drops/{id}`
- 200: `DropSummary & { manifest: { short_ref: string; restaurant_name: string; status: RoomStatus; eta_text: string | null }[] }`.
  - The manifest covers rooms in PLACING and later.
  - It holds no member or host names. `short_ref` is 4 letters derived from the room id.
- Errors: 401, 404 (`not-found`, including other campuses), 429.

### 3. `GET swiggy/addresses`
- Query: `page?` (≥1, default 1).
- Calls `get_addresses(page, pageSize=10)`.
- 200:
  ```ts
  { addresses: { id: string; label: string | null; summary: string /* one line, ≤ 80 chars, as returned */;
                 is_default: boolean; distance_m: number | null; near_campus: boolean | null }[];
    page: number; has_more: boolean; campus_hint: "Pick the saved Swiggy address at SVKM DJSCE Gate 1." }
  ```
- `distance_m` and `near_campus` (≤ `Campus.address_match_radius_m`, default 300) are computed only if the address carries lat/lng; otherwise they are `null`.
- Nothing is stored. The response is `no-store`.
- Errors: 401, 409 `swiggy-not-connected` / `swiggy-reauth-required`, 429, Swiggy 5xx family.

### 4. `GET restaurants`
- Query: `q` (1–64), `address_id` (`^[A-Za-z0-9_-]{1,64}$`), `offset?` (0–10000).
- Calls `search_restaurants(query, addressId, offset)`. It keeps only `availabilityStatus == "OPEN"` with `distanceKm * 1000 <= Campus.restaurant_radius_m` (default 3000).
- 200:
  ```ts
  { restaurants: { id: string; name: string; cuisines: string[]; rating_text: string | null;
                   eta_text: string | null; distance_text: string | null; cost_for_two_text: string | null;
                   veg_only: boolean | null }[];
    next_offset: number | null; radius_m: number; powered_by_swiggy: true }
  ```
- There are no images in M1.
- Errors: 401, 409 swiggy-*, 422 `validation-error`, 429.

### 5. `GET restaurants/{id}/menu`
- Query: `address_id`, `page?` (≥1).
- Calls `get_restaurant_menu(restaurantId, addressId, page, pageSize=8)`.
- 200:
  ```ts
  { restaurant: { id: string; name: string; is_open: boolean };
    categories: { name: string; items: MenuItemOut[] }[];   // subcategories flattened as "Cat · Sub"
    page: number; has_more: boolean; powered_by_swiggy: true }
  ```
- The result is cached per (connection, restaurant, address, page) for 10 min (ADR 0015).

### 6. `GET menu/search`
- Query: `q` (1–64), `address_id`, `restaurant_id?`, `veg_only?` (bool, sent as `vegFilter=1`), `offset?`.
- 200: `{ items: (MenuItemOut & { restaurant: { id: string; name: string } })[]; next_offset: number | null; powered_by_swiggy: true }`.

### 7. `POST rooms`
- Headers: `Idempotency-Key` (required).
- In:
  ```ts
  { drop_id: UUID; restaurant_id: string; address_id: string;
    replace_swiggy_cart_ack: true;               // literal true, else 422 cart-replace-ack-required
    split_from_code?: string; move_my_lines?: boolean /* default true when split_from_code */ }
  ```
- 201: `RoomState`. The caller is host and first member.
- Checks, in order:
  1. Profile complete.
  2. The drop is on the caller's campus and in phase `open`.
  3. The caller has no non-cancelled room in this drop.
  4. `address_id` is in the caller's `get_addresses` (first 3 pages).
  5. The restaurant is OPEN and within radius, read from page 1 of `get_restaurant_menu`. `restaurant_name` comes from Swiggy, never from the client.
  6. With `split_from_code`: the caller is a non-host member of that room, the room is DRAFT, and it has the same drop and restaurant. When `move_my_lines` is set, the caller's lines move to the new room in one transaction, and **both** room versions increment.
- Errors: 401, 403 `not-room-member` (split), 409 `drop-not-open` / `already-hosting-in-drop` / `restaurant-not-open` / swiggy-*, 422 `profile-incomplete` / `cart-replace-ack-required` / `address-not-found` / `restaurant-out-of-radius` / `validation-error`, 428, 429.

### 8. `GET rooms/mine`
- 200: `{ rooms: { code: string; status: RoomStatus; is_host: boolean; restaurant_name: string; drop: DropSummary; current_order_id: UUID | null; updated_at: DateTime }[] }`.
- Covers rooms where the caller is a member and the drop date is ≥ today − 1 day.
- Sorted by `drop.delivery_target` ascending.

### 9. `GET rooms/{code}`
- 200: `{ preview: RoomPreview; state: RoomState | null }`. `state` is non-null only for members.
- Any signed-in user on the same campus may see the preview; this is the share-link landing.
- Errors: 401, 404, 429.

### 10. `POST rooms/{code}/join`
- No body.
- 200: `RoomState`. Idempotent: a member gets the current state back.
- Allowed only in DRAFT with drop phase `open`. Members do **not** need Swiggy.
- Errors: 401, 404, 409 `room-state-conflict` / `drop-not-open`, 422 `profile-incomplete`, 429.

### 11. `GET rooms/{code}/menu`
- Query: `page?`, `q?` (when `q` is present, it calls `search_menu` with `restaurantIdOfAddedItem` scoping to the room's restaurant).
- Uses the **host's** connection and the room's `address_id`.
- 200: same shape as #5.
- If the host's connection is revoked, returns 409 `swiggy-reauth-required` with detail "The host needs to reconnect Swiggy".

### 12. `PUT rooms/{code}/lines`
- Headers: `If-Match: <version>` (required).
- In: `{ member_id?: UUID; lines: { menu_item_id: string; quantity: number /* 1..20 */ }[] /* ≤ 30, unique ids */ }`.
  - It **replaces** the target member's lines.
  - `member_id` defaults to the caller. Another member's id is allowed only for the host, and only in LOCKED, SYNCED, AWAITING_CONFIRM, CART_CHANGED or FAILED, and only to **reduce** (lower quantities or remove ids).
  - A host reduction moves the room back to LOCKED and clears `synced_cart`, so a re-sync is needed.
- In DRAFT, any member may set their own lines freely.
- The server resolves `name`, `unit_price_paise` and `is_veg` from the cached menu (host token), **never from the client**. An item not orderable returns 422 `menu-item-unavailable`.
- Cap: if the new `items_total_paise` is above 100000, returns 409 `cart-cap-exceeded` with `split_suggested: true`. Nothing changes.
- 200: `RoomState` (version incremented).
- Errors: 401, 403 `not-room-member` / `host-only`, 404, 409 `room-state-conflict` / `cart-cap-exceeded`, 412 `version-conflict`, 422, 428, 429.

### 13. `GET rooms/{code}/state`
- Query: `since?` (integer version).
- 200: `RoomState`, with header `X-Room-Version`.
- 204: when `since == version`. There is no body, and the response still carries `X-Room-Version`.
- Behaviour: a **lazy cut-off lock** runs first (ADR 0013). It is cheap: one indexed read, plus a short transaction only when due. There is **no upstream call** on this endpoint.
- Errors: 401, 403, 404, 429.

### 14. `POST rooms/{code}/lock`
- No body. Host only. Transition: DRAFT → LOCKED (an early lock before cut-off is allowed).
- 200: `RoomState`.
- Errors: 409 `room-state-conflict` / `room-empty`.

### 15. `POST rooms/{code}/sync`
- In: `{ replace_swiggy_cart_ack: true }`.
- Allowed from LOCKED, SYNCED, AWAITING_CONFIRM, CART_CHANGED or FAILED, then → SYNCED. Any outstanding confirmation token is superseded.
- Steps (ADR 0015):
  1. Check `host-cart-busy`.
  2. `flush_food_cart`.
  3. `update_food_cart(addressId, restaurantId, restaurantName, cartItems = merged lines)`.
  4. `get_food_cart(addressId, restaurantName)`.
  5. Verify every merged `menu_item_id` and quantity. On a mismatch, return 409 `swiggy-cart-mismatch` and the room stays where it was.
  6. Store `synced_snapshot`, `synced_items_hash` and `synced_to_pay_paise`.
- If `to_pay > 100000`, the room is still SYNCED but `synced_cart.cap.state = "blocked"`. The confirmation step then refuses.
- 200: `RoomState`.
- Errors: 403, 409 `room-state-conflict` / `room-empty` / `host-cart-busy` / `restaurant-not-open` / `swiggy-cart-mismatch` / swiggy-*, 422 `cart-replace-ack-required` / `swiggy-tool-error`, 429.

### 16. `GET rooms/{code}/coupons`
- Query: `payment_method` (`COD` | `UPI`). Requires SYNCED or AWAITING_CONFIRM.
- Calls `fetch_food_coupons(restaurantId, addressId)`.
- 200:
  ```ts
  { payment_method: PaymentMethod;
    best: Coupon | null;               // highest discount_paise among applicable coupons valid for the method
    coupons: Coupon[];                 // applicable first, then others; never invented
    hidden_for_cod: number;            // count of UPI-only or unknown-validity coupons hidden under COD
    powered_by_swiggy: true }
  interface Coupon { code: string; title: string; description: string | null;
                     discount_paise: number | null; applicable: boolean;
                     valid_for: PaymentMethod[] | null /* null = Swiggy did not say */ }
  ```
- Under COD, coupons whose COD validity is unknown or false are **not** listed (live finding 6).

### 17. `POST rooms/{code}/coupon`
- In: `{ code: string | null; payment_method: PaymentMethod }`.
  - A `code` calls `apply_food_coupon(couponCode, addressId)` and then `get_food_cart`.
  - `null` removes the coupon. No tool supports removal, so it runs a full re-sync (flush, update, get).
- The coupon counts as applied only when `coupon_discount > 0`. Otherwise `synced_cart.coupon.state = "suggested"`, and the UI copy reads "Suggested by Swiggy, not applied".
- Allowed from SYNCED or AWAITING_CONFIRM, then → SYNCED (the token is superseded). The version increments.
- 200: `RoomState`.
- Errors: 409 `room-state-conflict`, 422 `swiggy-tool-error` (for example "coupon needs online payment").

### 18. `GET rooms/{code}/payment-options`
- Calls `get_payment_options(addressId)`.
- 200: `{ cod: boolean; upi: boolean; upi_flow: "bridge_qr" | null; default: PaymentMethod }`.
  - `upi` is true if `platforms.desktop.methods[]` is non-empty, which means we use `generateUPIQR=true`.
  - `cod` comes from the `cod` field.
  - When `platforms` is absent, `upi` is false.
- We never collect a UPI ID.

### 19. `POST rooms/{code}/confirmation`
- In: `{ payment_method: PaymentMethod; expected_to_pay_paise: number; expected_version: number }`.
- Allowed from SYNCED or AWAITING_CONFIRM.
- Behaviour:
  1. Fresh `get_food_cart`.
  2. Compare the items hash and `to_pay` with `synced_*` and with `expected_to_pay_paise`. On a difference, return 409 `price-changed` with the new `synced_cart`; the room is updated to the new snapshot and its version incremented.
  3. Check the cap.
  4. Check the method is available (`get_payment_options`).
  5. Issue the token (ADR 0011) and supersede earlier tokens.
  6. Transition → AWAITING_CONFIRM.
- 201:
  ```ts
  { confirmation_token: string; expires_at: DateTime /* now + 300 s */; room_version: number;
    summary: { restaurant_name: string; payment_method: PaymentMethod; drop: DropSummary;
               items: SyncedCartOut["items"]; pricing: SyncedCartOut["pricing"]; coupon: SyncedCartOut["coupon"];
               shares_preview: { member_id: UUID; display_name: string; amount_due_paise: number }[]; // ADR 0017
               late_warning: boolean;  // now + 30 min > delivery_target
               cancel_note: "To cancel after placing, use the Swiggy app." } }
  ```
- Errors: 403, 409 `room-state-conflict` / `price-changed` / `cart-cap-exceeded` / `payment-method-unavailable`, 412 (`expected_version` stale), 429, swiggy-*.

### 20. `POST rooms/{code}/place`
- Headers: `Idempotency-Key` (required; the client creates one per opened ConfirmSheet).
- In: `{ confirmation_token: string }`.
- Behaviour: ADR 0012.
  1. Lock the row.
  2. AWAITING_CONFIRM is required. PLACING returns 409 `placement-in-progress`; PENDING_PAYMENT and later return 409 `already-placed`.
  3. Verify and consume the token.
  4. → PLACING, and create the `Order` attempt.
  5. Commit.
  6. Re-read the cart and compare it with the token binding. On a difference: → CART_CHANGED and 409 `cart-changed`.
  7. `place_food_order` **once**.
  8. Classify the outcome: definite, ambiguous (check-then-retry) or unknown.
- 201 (COD placed): `{ order_id: UUID; room_status: "PLACED"; payment: null; message: "Order placed with Swiggy." }`.
- 202 (UPI): `{ order_id; room_status: "PENDING_PAYMENT"; payment: PaymentOut; message: "Complete the payment to place your order." }`. The UI must not show "placed".
- 202 (unknown): `{ order_id; room_status: "PLACING"; payment: null; message: "We're checking your order with Swiggy. Don't place it again." }`. The client polls `GET orders/{id}`.
- Errors:
  - 403
  - 409 `room-state-conflict` / `placement-in-progress` / `already-placed` / `confirmation-invalid` / `cart-changed`
  - 422 `swiggy-tool-error` (definite rejection; the room → FAILED)
  - 428, 429
- Upstream 5xx or a timeout never surfaces as an error here: it becomes the 202 "checking" response.

### 21. `POST rooms/{code}/cancel`
- Host only. From DRAFT, LOCKED, SYNCED, AWAITING_CONFIRM, CART_CHANGED or FAILED, then → CANCELLED.
- If the room was ever synced, it calls `flush_food_cart` best-effort; a failure is ignored and audited.
- 200: `RoomState`.
- PLACING and later return 409 with detail "To cancel after placing, use the Swiggy app." We never show a phone number.

### 22. `GET orders/{id}`
- `id` is our `Order` UUID.
- 200:
  ```ts
  { id: UUID; room_code: string; room_status: RoomStatus; is_host: boolean;
    restaurant_name: string; payment_method: PaymentMethod;
    placed_at: DateTime | null;                       // set only on PLACED
    pricing_snapshot: { items: SyncedCartOut["items"]; pricing: SyncedCartOut["pricing"];
                        coupon: SyncedCartOut["coupon"] };
    pickup: { code: string | null;                   // 4 digits, members only, PLACED..AT_POINT; else null
              point: PickupPointOut; drop: DropSummary };
    eta_text: string | null; swiggy_status_text: string | null;
    handed_over_at: DateTime | null;
    swiggy_order_ref: string | null;                  // host only: last 6 chars of the Swiggy order id
    payment: PaymentOut | null;                       // UPI only
    checking: boolean;                                // room is PLACING (unknown outcome)
    powered_by_swiggy: true }
  ```
- While the room is PLACING, each call (throttled to one upstream lookup per 10 s per order) runs the reconciliation lookup (ADR 0012). It **never** re-sends.

### 23. `GET orders/{id}/payment-status`
- Behaviour: at most **one** upstream `check_payment_status` per request, and none if the last check was under 5 s ago. In that case it returns the cached state with the remaining `next_poll_after_ms`. Cap and `confirm_order` rules: ADR 0016.
- 200: `{ order_id: UUID; room_status: RoomStatus; payment: PaymentOut }`.
- Errors: 409 `payment-not-pending` (COD, or the room is not PENDING_PAYMENT and the payment is not terminal).

### 24. `GET orders/{id}/track`
- Allowed in PLACED, TRACKING or AT_POINT (the last tracked state is returned in HANDED_OVER).
- Upstream `track_food_order(orderId)` runs at most once per 10 s **per order across all callers**; otherwise the result is cached.
- Transitions: PLACED → TRACKING on the first success; DELIVERED-like status → AT_POINT; a cancelled status → CANCELLED (ADR 0010).
- 200:
  ```ts
  { order_id: UUID; room_status: RoomStatus; swiggy_status_text: string | null; eta_text: string | null;
    track_url: string | null /* https *.swiggy.com only */; fetched_at: DateTime; cached: boolean;
    next_poll_after_ms: number /* >= 10000 */; powered_by_swiggy: true }
  ```

### 25. `GET orders/{id}/split`
- Available from PLACED onwards; earlier returns 409 `split-not-ready`.
- 200:
  ```ts
  { order_id: UUID; to_pay_paise: number; items_total_paise: number; extras_signed_paise: number;
    rule: "items_plus_equal_extras" | "proportional_fallback";
    host_vpa_set: boolean;
    entries: { member_id: UUID; display_name: string; is_host: boolean;
               items_subtotal_paise: number; extras_share_signed_paise: number; amount_due_paise: number;
               status: "due" | "marked_paid" | "confirmed"; marked_paid_at: DateTime | null; confirmed_at: DateTime | null;
               upi_link: string | null }[];  // only on the caller's own non-host entry, only if host VPA is set
    note: "Campus Drop never moves money. Settle with your host directly." }
  ```
- Invariant: Σ `amount_due_paise` == `to_pay_paise` (ADR 0017).

### 26. `POST orders/{id}/split/{memberId}/mark-paid`
- No body.
  - A member on their own entry: `due → marked_paid`.
  - The host on any entry: `due|marked_paid → confirmed`.
  - The host's own entry is created as `confirmed`.
- 200: the split (as #25).
- Errors: 403, 409 `room-state-conflict` (an invalid entry transition).

### 27. `PUT orders/{id}/split/host-vpa`
- In: `{ vpa: string | null }`, matching `^[A-Za-z0-9._-]{2,256}@[A-Za-z]{2,64}$`.
- Stored Fernet-encrypted on the room (`host_vpa_ct`). `null` clears it.
- Never logged and never in `me/export` for anyone but the host.
- 204.
- Copy: "Optional. Lets friends pay you back from their UPI app. We never use it to charge anyone."
- `upi_link` format: `upi://pay?pa=<vpa>&pn=<host first name>&am=<rupees with 2 dp>&cu=INR&tn=Campus%20Drop%20<short_ref>`, URL-encoded.

### 28. `GET marshal/queue`
- Query:
  - `drop_id?`: default is the campus drop whose `delivery_target` is closest to now within ±90 min, campus = marshal's section's campus.
  - `kind?`: `"drop_order"` (M1 only; M3 adds `"fest_preorder"`).
- 200:
  ```ts
  { drop: DropSummary | null; generated_at: DateTime;
    orders: { order_id: UUID; short_ref: string; host_first_name: string; member_count: number; item_count: number;
              room_status: RoomStatus; eta_text: string | null; placed_at: DateTime; handed_over_at: DateTime | null }[];
    counts: { placed: number; at_point: number; handed_over: number };
    batching: { available: false; label: "Requires Swiggy dispatch integration" } }
  ```
- Covers rooms in PLACED..HANDED_OVER only. Never codes, phone numbers or addresses.

### 29. `POST marshal/handover`
- In: `{ kind?: "drop_order" /* default */; drop_id: UUID; code: string /* ^[0-9]{4}$ */ }`.
- 200: `{ order_id: UUID; short_ref: string; host_first_name: string; item_count: number; handed_over_at: DateTime }`.
- Behaviour:
  - Matches `HMAC(scope="drop:<id>", code)` among orders in PLACED, TRACKING or AT_POINT.
  - → HANDED_OVER, setting `handed_over_at` and `handed_over_by`.
  - Every failure counts toward the 10-per-10-minute limit per (marshal, drop).
- Errors: 400 `pickup-code-invalid`, 403, 409 `already-handed-over`, 429 `pickup-attempts-exceeded`.

## 5. Data model (M1)

General rules are as in M0:
- UUID primary keys and `created_at`/`updated_at`.
- `TextChoices` with a check constraint and a `(status, created_at)` index.
- RLS enabled with no policies.
- No full Swiggy responses stored.
- New tables are added to `enable_rls`.

### campus (changes)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **Campus** (+fields) | `latitude` Decimal(9,6) null; `longitude` Decimal(9,6) null; `restaurant_radius_m` PositiveInt default 3000; `address_match_radius_m` PositiveInt default 300; `auto_merge_gap_minutes` PositiveSmallInt default 0 | Check lat between -90 and 90 and lng between -180 and 180 when not null |
| **DropWindow** (new) | `id`; `campus` FK CASCADE; `pickup_point` FK PROTECT; `date` Date; `break_start` Time; `delivery_target` DateTime; `cutoff_at` DateTime; `status` `scheduled`/`cancelled`; `merged_into` FK self null SET_NULL; `sections` M2M Section; `created_at`; `updated_at` | Unique `(campus, pickup_point, date, break_start)`; Check `cutoff_at < delivery_target`; Check `merged_into_id <> id`; Check status in choices; Index `(campus, date)`, `(status, created_at)`, `(cutoff_at)` |

`seed_demo` adds:
- DJSCE coordinates: approximate public location, to be verified by the team in admin.
- Today's and the next 7 days' windows, through `ensure_windows`.

### drop (new app)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **GroupRoom** | `id`; `drop` FK DropWindow PROTECT; `host` FK User null **SET_NULL**; `restaurant_id` Char(64); `restaurant_name` Char(200); `address_id` Char(64); `invite_code` Char(6); `status` Char(20) RoomStatus default DRAFT; `version` PositiveInt default 1; `split_from` FK self null SET_NULL; `cart_replace_ack_at` DateTime; `locked_at` null; `synced_at` null; `synced_snapshot` JSONB null (our normalised `SyncedCartOut` minus `cap`); `synced_items_hash` Char(64) blank; `synced_to_pay_paise` PositiveInt null; `payment_method` Char(3) blank; `coupon_code` Char(64) blank; `host_vpa_ct` Binary null; `cancel_reason` Char(32) blank (`host`, `account_deleted`, `admin`, `swiggy_cancelled`); `created_at`; `updated_at` | Unique `invite_code`; Check status in choices; Check `version >= 1`; Check `status IN ('DRAFT','CANCELLED') OR locked_at IS NOT NULL`; Check `status NOT IN ('SYNCED','AWAITING_CONFIRM','PLACING') OR synced_to_pay_paise IS NOT NULL`; Check `payment_method IN ('', 'COD', 'UPI')`; **Partial unique** `(host, drop)` WHERE `status <> 'CANCELLED'` (`drop_room_one_per_host_drop`); **Partial unique** `(host)` WHERE `status IN ('SYNCED','AWAITING_CONFIRM','PLACING','PENDING_PAYMENT')` (`drop_room_one_cart_holder`); Index `(drop, status)`, `(status, created_at)`, `(status, updated_at)` |
| **RoomMember** | `id`; `room` FK CASCADE; `user` FK User CASCADE; `is_host` bool; `joined_at` | Unique `(room, user)`; Partial unique `(room)` WHERE `is_host`; Index `(user, joined_at)` |
| **CartLine** | `id`; `room` FK CASCADE; `member` FK RoomMember CASCADE; `menu_item_id` Char(64); `name` Char(200); `unit_price_paise` PositiveInt; `quantity` PositiveSmallInt; `is_veg` bool null; `created_at`; `updated_at` | Unique `(member, menu_item_id)`; Check `quantity BETWEEN 1 AND 20`; Check `unit_price_paise <= 100000`; Index `(room)` |
| **Order** (one row per placement attempt) | `id`; `room` FK CASCADE; `drop` FK DropWindow PROTECT (denormalised for the code scope); `seq` PositiveSmallInt; `is_current` bool; `payment_method` Char(3); `placement_outcome` `sending`/`accepted`/`rejected`/`ambiguous`/`adopted`/`superseded`; `send_count` PositiveSmallInt default 0; `first_sent_at` null; `swiggy_order_id` Char(64) blank; `paas_id` Char(128) blank; `cart_id` Char(128) blank; `echo_lat` Char(32) blank; `echo_lng` Char(32) blank (echoed byte-for-byte; wiped at terminal); `bridge_url` Text blank (wiped at terminal); `payment_state` `none`/`pending`/`paid`/`failed`/`cancelled`/`refund_initiated`/`cart_changed`/`unresolved`; `payment_deadline_at` null; `last_payment_check_at` null; `confirm_order_called_at` null; `pricing_snapshot` JSONB (items, pricing, coupon); `to_pay_paise` PositiveInt; `items_hash` Char(64); `placed_at` null; `pickup_code_hash` Char(64) blank; `pickup_code_ct` Binary null; `eta_text` Char(120) blank; `swiggy_status_text` Char(64) blank; `last_tracked_at` null; `track_url` Char(500) blank; `handed_over_at` null; `handed_over_by` FK User null SET_NULL; `reconcile_until` null; `last_lookup_at` null; `created_at`; `updated_at` | Unique `(room, seq)`; **Partial unique** `(room)` WHERE `is_current`; **Partial unique** `(swiggy_order_id)` WHERE `swiggy_order_id <> ''`; **Partial unique** `(drop, pickup_code_hash)` WHERE `pickup_code_hash <> '' AND handed_over_at IS NULL`; Check `to_pay_paise <= 100000`; Check `send_count BETWEEN 0 AND 2`; Check `payment_method IN ('COD','UPI')`; Check `payment_state` in choices; Check `placement_outcome` in choices; Check `(pickup_code_hash = '') = (pickup_code_ct IS NULL)`; Check `payment_method = 'UPI' OR payment_state = 'none'`; Index `(drop, created_at)`, `(payment_state, payment_deadline_at)`, `(placement_outcome, reconcile_until)` |
| **SplitEntry** | `id`; `order` FK CASCADE; `member` FK RoomMember CASCADE; `items_subtotal_paise` PositiveInt; `extras_share_signed_paise` Integer; `amount_due_paise` PositiveInt; `status` `due`/`marked_paid`/`confirmed`; `marked_paid_at` null; `confirmed_at` null; `created_at` | Unique `(order, member)`; Check `amount_due_paise = items_subtotal_paise + extras_share_signed_paise`; Check status in choices; Check `status <> 'marked_paid' OR marked_paid_at IS NOT NULL`; Check `status <> 'confirmed' OR confirmed_at IS NOT NULL` |
| **RoomStatusEvent** (append-only, payload-free) | `id`; `room` FK CASCADE; `from_status`; `to_status`; `actor` `host`/`member`/`system`/`marshal`; `created_at` | Index `(room, created_at)`, `(to_status, created_at)` (M4 KPIs) |

### core (addition)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **ConfirmationToken** (ADR 0011) | `id` uuid (= token `jti`); `user` FK CASCADE; `purpose` `food_place`/`dineout_book`/`scenes_order`; `subject_id` uuid; `binding_hash` Char(64); `expires_at`; `consumed_at` null; `superseded_at` null; `created_at` | Check purpose in choices; Check `expires_at > created_at`; Check `consumed_at IS NULL OR superseded_at IS NULL`; Index `(purpose, subject_id, created_at)`, `(expires_at)` |

### Deletion and retention
- **`DELETE me`:**
  - Before the user row is deleted, the account service cancels the user's hosted rooms in DRAFT..AWAITING_CONFIRM (`cancel_reason=account_deleted`, best-effort flush).
  - `GroupRoom.host` becomes NULL. Placed orders stay for the other members, with the host shown as "Deleted user".
  - The user's `RoomMember` rows cascade to their lines and split entries.
- **`me/export` adds:** rooms (code, restaurant name, status, drop date), own lines, orders (status, `to_pay`, placed_at, handed_over_at), own split entries, and own `host_vpa` (host only).
- **`purge_expired` adds:**
  - `ConfirmationToken`: 1 day after expiry.
  - Order echo fields (`echo_lat`, `echo_lng`, `bridge_url`, `paas_id`, `cart_id`): wiped as soon as the payment is terminal. A sweep also catches any left after 1 day.
  - Rooms, lines, orders, split entries and status events: deleted 90 days after the drop date.
  - DropWindows: deleted 180 days after their date if they have no rooms.

## 6. Settings and env (M1)
- `DROP_DELIVERY_OFFSET_MIN=5`
- `DROP_CUTOFF_LEAD_MIN=35`
- `DROP_CART_CAP_PAISE=100000` (our policy; not configurable above 100000 without an ADR)
- `CONFIRMATION_TOKEN_TTL_SECONDS=300`
- `PAYMENT_POLL_MIN_MS=5000`
- `PAYMENT_WALL_CLOCK_CAP_SECONDS=300`
- `TRACK_POLL_MIN_SECONDS=10`
- `PLACEMENT_RECONCILE_WINDOW_SECONDS=600`
- `CONFIRMATION_TOKEN_SECRET` (exists)
- `FERNET_KEYS` (exists)
- `HASH_PEPPER` (exists)

## 7. Non-negotiables check (M1)

| Rule | How M1 satisfies it |
|---|---|
| Backend-only external calls | Every Swiggy call is in `apps/api/swiggy/tools/food.py`. The browser gets only our JSON. `bridge_url` and `track_url` are runtime data allowlisted to `https://*.swiggy.com` (or the fake base in fake mode), never bundled |
| Confirmation tokens | #19 issues an HMAC token binding room, version, items hash, `to_pay`, method, coupon and expiry. #20 verifies it, consumes it once and re-reads the cart before sending (ADR 0011) |
| No blind retry | `place_food_order` is `retry_class="never"`. Ambiguous outcomes go through check-then-retry with `get_food_orders(activeOnly=true)`, at most one re-send per token. Unknown outcomes reconcile by lookup only (ADR 0012) |
| Swiggy limits | ₹1,000 cap on the estimate and on `to_pay` (our policy; Swiggy states no cart-value limit). One restaurant per room, with flush before sync. No scheduling. COD or UPI via bridge, never a UPI ID. Tracking ≥ 10 s and payment polling ≥ 5 s, enforced server-side |
| DPDP | Payload-free audit and status events. Hashed pickup codes. Fernet VPA. Payment echo fields wiped at terminal. Addresses never stored (only `address_id`). Retention in section 5 |
| Brand | `powered_by_swiggy` flag on every Swiggy-derived response. The UI places the badge next to results, cart, confirmation and tracking. Batching is labelled "Requires Swiggy dispatch integration" |
| Swiggy-internal | Dispatch batching, scheduled delivery, shared carts, student pricing and in-app cancellation are listed in `docs/swiggy-dependencies.md` |

## 8. Deviations from the live samples (2026-12-16, `docs/swiggy-live-samples-2026-12-16.md`)

Agreed by the coordinator; they supersede ADR 0015 point 4 and the `orderable` comment in section 3.

1. **Orderable rule.** `MenuItemOut.orderable` is true when the item is in stock (`inStock` is `1`; an absent key is not confirmed, so false), every variation group has a `default: 1` in-stock choice, and no addon group is mandatory (`minAddons > 0`). Items with only optional addons stay orderable without addons.
2. **Line price.** `unit_price_paise` is the base price plus the additive prices of the default variations, from the host-token menu cache. `CartLine.variants` (JSON, `[{group_id, variation_id}]`) stores those defaults, and sync sends them as `variants` in `update_food_cart`. The model gains this column (not in section 5).
3. **Empty address list.** `GET swiggy/addresses` returns `{addresses: [], page: 1, has_more: false, ...}` with 200 when Swiggy reports `no_saved_address`. The UI shows "Save your campus address in the Swiggy app, then come back."
4. **Payment options.** `GET rooms/{code}/payment-options` adds `any_available: boolean`. When `allMethods` is empty or `agenticPaymentEligible` is false, `upi` is false. `cod` is true only when Swiggy returns a `cod` entry. If neither is true, `any_available` is false and the UI shows "No payment method available".
5. **Default choice names.** `MenuItemOut` adds `default_variation_text: string | null`: the names of the default variations that are sent with an orderable item, joined with " · " (for example "Dal Makhani · Gulab Jamun"). It is null when the item has no default variations or is not orderable.
