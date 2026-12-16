# M1 C1 Campus Drop: plan

- Status: ready to build (16 Dec 2026). Pace per `docs/plans/M1-M3-kickoff.md`: no review stop. We still **stop before any live placement call** and before any new dependency.
- Branch: `feat/m1-campus-drop` (from `feat/m0-foundation`).
- Contract: `docs/api-contract-m1.md`.
- ADRs: 0010–0018.

## Scope
**In scope:**
- Drop windows (sections and breaks, shared and merged).
- Home timeline.
- Discovery through Swiggy:
  - saved address pick;
  - restaurant search with OPEN and radius filter;
  - menu;
  - menu search.
- Group rooms:
  - create, share and join;
  - per-member lines;
  - 2.5 s polling;
  - cap meter;
  - split into a second room.
- Lock: early or at cut-off (lazy plus command).
- Sync to the host's Swiggy cart (flush-first).
- Coupons, COD-aware.
- Payment options.
- Confirmation token.
- Placement:
  - COD;
  - UPI bridge with payment loop;
  - check-then-retry.
- Tracking (≥ 10 s).
- Pickup code.
- Marshal console.
- Split ledger with optional host VPA deep link.
- Pooling manifest, labelled.
- Fake MCP food domain (stateful).

**Out of scope:**
- Item variants and addons. Items that need customisation are shown disabled (ADR 0015).
- `create_address` and `delete_address`.
- Order cancellation; the copy points to the Swiggy app.
- `intentApp` mobile UPI.
- Instamart.
- `/ops` KPIs (M4). M1 only writes `RoomStatusEvent` for them.

### Rules recorded for this milestone
- **₹1,000 cap is our product rule.** Swiggy's `place_food_order` says there is no cart-value limit. We still cap both the pre-sync estimate and Swiggy's `to_pay` at 100000 paise, and offer a split into a second room with a second host. `docs/swiggy-dependencies.md` records it as our policy, not a Swiggy limit.
- **The host picks a saved Swiggy address at campus.** We never call `create_address`, which needs a phone number. With several addresses the host must confirm one.
- **Syncing replaces the host's Swiggy cart.**
  - The host acknowledges this at room creation and on every sync.
  - Sync always calls `flush_food_cart` before `update_food_cart`, because a different restaurant silently replaces the cart and the same restaurant could merge with personal items.
- **PENDING_PAYMENT is never shown as placed.** There is no pickup code and no split until PLACED.
- **COD-valid coupons only when paying COD.** Unknown validity is hidden under COD.
- **A suggested coupon (`coupon_discount = 0`) is never shown as applied.** The copy reads "Suggested by Swiggy, not applied".
- **`to_pay` is shown from the cart, never recomputed.** `item_total` is read through `item_total_strike_off`.

## Acceptance checklist (BUILD_PROMPT §6.2 plus contract; each item maps to a test)
- [ ] `ensure_windows` creates one drop per distinct break start, with target = start + 5 min and cut-off = target − 35 min. Shared breaks share a drop. An admin merge sets target = latest start + 5 and moves DRAFT rooms. (pytest + freezegun)
- [ ] `GET campus/today` shows my drop, countdown inputs and `open_room_count` / `placed_order_count`. (pytest, Vitest DropTimeline)
- [ ] Restaurant search returns only OPEN and in-radius restaurants, with veg-only, rating and ETA passed through as strings. (pytest fake)
- [ ] A host without Swiggy cannot create a room (409). A member without Swiggy can join and add items via `rooms/{code}/menu`. (pytest + Playwright)
- [ ] The client never supplies prices. Line prices equal the menu cache. A non-orderable item returns 422. (pytest)
- [ ] The cap meter warns at ≥ 80% and blocks above 100% on the estimate. `PUT lines` over the cap returns 409 `cart-cap-exceeded` with `split_suggested`. A split creates a second room with a second host and moves the caller's lines. (pytest, Vitest CapMeter, Playwright)
- [ ] `If-Match` is enforced (428 or 412). `state?since=` returns 204 when unchanged. `state` makes no MCP call. (pytest)
- [ ] Rooms lock at cut-off on access (lazy) and through `lock_due_rooms`. Members cannot edit after lock. (pytest + freezegun)
- [ ] Sync flushes, then updates, then gets. The Swiggy cart is verified against merged lines. A mismatch returns 409 and leaves the room LOCKED. `to_pay` above the cap blocks confirmation. (pytest fake, including the `cart_replace` scenario)
- [ ] Coupons under COD list only COD-valid ones. A suggested coupon with discount 0 shows `state="suggested"`. Removal re-syncs. (pytest)
- [ ] Payment options come from `get_payment_options`. UPI is hidden when `platforms` is absent. (pytest)
- [ ] Confirmation returns 409 `price-changed` when the fresh cart differs from what the user saw. The token is single use, superseded on coupon change, expires at 300 s, and is bound to version, items hash, `to_pay`, method and coupon. (pytest + hypothesis)
- [ ] **Double-tapping place cannot create two orders:** same key replays; a different key gets 409; two parallel calls produce one send. (pytest concurrency + Playwright double-click)
- [ ] **Stale cart yields `cart_changed` handling:** the pre-place re-read differs, so the room → CART_CHANGED with no send, then re-sync and re-confirm works. The UPI `cart_changed` status is handled the same way. (pytest + Playwright)
- [ ] Ambiguous placement:
  - `place_timeout_created` → adopted.
  - `place_timeout_not_created` → exactly one re-send.
  - `place_lookup_fails` → PLACING, then reconcile, then adopt or FAILED at 10 min, with no re-send. (pytest)
- [ ] UPI:
  - `bridge_url` allowlisted;
  - polls ≥ 5 s, enforced server-side;
  - every status mapped;
  - `confirm_order` at most once and never on FAILED or REFUND-INITIATED;
  - unresolved after the cap. (pytest + Playwright `drop-upi.spec.ts`)
- [ ] Tracking calls upstream at most once per 10 s per order across all callers. PLACED → TRACKING → AT_POINT. The client interval is ≥ 10 s. (pytest + Vitest hook)
- [ ] The pickup code is 4 digits, unique among live orders in the drop, hashed plus Fernet, and shown only to members from PLACED. Marshal handover with an attempt limit of 10 per 10 min. (pytest)
- [ ] Split: Σ shares == `to_pay` and no negatives (hypothesis). Host remainder. Ledger transitions. The UPI link appears only if the host set a VPA. (pytest, Vitest)
- [ ] **Every money figure in the UI equals the server value.** Playwright compares the rendered ₹ strings with the API JSON on cart, confirm, order and split screens.
- [ ] "Powered by Swiggy" appears next to restaurant results, menu, synced cart, ConfirmSheet and tracking. The concept banner is present. Batching is labelled "Requires Swiggy dispatch integration". (Playwright + design review)
- [ ] Full journey green in fake mode: `apps/web/e2e/drop.spec.ts` and `drop-upi.spec.ts`, with axe and no serious violations.
- [ ] **Human-run live COD order** under ₹1,000 tracks to completion. A team member places it; Claude does not.
- [ ] Coverage ≥ 85% on `drop/` and `swiggy/`. mypy strict, ruff, eslint and tsc are clean. The TS client is regenerated.

## File tree (new or changed)
```
apps/api/
  campus/models.py                         + Campus lat/lng/radius fields, DropWindow (+ sections M2M)
  campus/migrations/0002_drop_windows.py   + RLS for new table
  campus/services/drops.py                 ensure_windows, merge_windows, phase(), my_drop()
  campus/services/pickup_codes.py          issue(scope) / match(scope, code) (shared with M3)
  campus/admin.py                          DropWindow admin + "Merge selected windows" action; Campus fields
  campus/api.py, schemas.py                + GET campus/today, GET drops/{id}
  campus/management/commands/generate_drops.py
  campus/services/seed.py                  + campus coords, windows for 7 days
  drop/                                    NEW app
    apps.py, models.py, admin.py (read-only views), migrations/0001_initial.py (+RLS)
    schemas.py, api.py                     rooms, orders, marshal routers
    services/state.py                      ALLOWED table, transition()            (ADR 0010)
    services/rooms.py                      create/join/lines/split/cancel, invite codes
    services/cutoff.py                     lock_if_due                            (ADR 0013)
    services/menu_cache.py                 host-token menu cache, orderable()     (ADR 0015)
    services/sync.py                       flush → update → get → verify → snapshot
    services/coupons.py, payment_options.py
    services/confirmation_food.py          binding builder for food_place
    services/placement.py                  check-then-retry, reconcile            (ADR 0012)
    services/payment.py                    payment loop                           (ADR 0016)
    services/tracking.py                   10 s server cache, status mapping
    services/split.py                      compute_split, ledger                  (ADR 0017)
    services/marshal.py                    queue, handover
    services/export.py                     contributes to me/export
    management/commands/lock_due_rooms.py, reconcile_placements.py
    tests/ test_state.py test_rooms.py test_cutoff.py test_sync.py test_confirmation.py
           test_placement.py test_placement_concurrency.py test_payment.py test_tracking.py
           test_split_props.py test_marshal.py test_api_*.py
  core/models.py                           + ConfirmationToken (migration 0003 + RLS)
  core/services/confirmation.py            issue / verify_and_consume              (ADR 0011)
  core/services/account.py                 cancel hosted rooms before delete; export hooks
  core/management/commands/purge_expired.py  + tokens, echo fields, 90-day drop data
  swiggy/tools/__init__.py, money.py       to_paise (Decimal), parse helpers
  swiggy/tools/food.py                     typed wrappers (extra="allow"): get_addresses, search_restaurants,
                                           get_restaurant_menu, search_menu, update_food_cart, get_food_cart,
                                           flush_food_cart, fetch_food_coupons, apply_food_coupon,
                                           get_payment_options, place_food_order, check_payment_status,
                                           confirm_order, get_food_orders, track_food_order
  swiggy/retry.py                          + confirm_order, create_cart, create_event_cart in SAFE_TOOLS
  swiggy/errors.py                         + mapped copy for known tool messages (cart changed, coupon needs UPI)
  config/api.py                            mount drop routers
  config/settings/base.py                  M1 env (contract §6); INSTALLED_APPS += drop
apps/fake-mcp/
  fixtures/tools_food.json                 re-recorded input schemas per docs/swiggy-live-tools-2026-12-16.md
  fake_mcp/food/                           NEW stateful domain: data.py (fictional restaurants/menus/addresses/
                                           coupons), carts.py (per-user cart, replace-on-restaurant-switch),
                                           orders.py (place, payment state machine, tracking timeline),
                                           handlers.py (tool → handler)
  fake_mcp/pay_page.py                     GET /_fake/pay/{paasId} "Simulate paid / failed" page (bridge target)
  fake_mcp/control.py                      POST /_fake/arm {scenario, user?, count?}, POST /_fake/reset (tests only)
  tests/                                   handler unit tests
apps/web/src/
  features/drop/
    api.ts (TanStack Query hooks from packages/api-client), domain.ts (cap thresholds, phase copy)
    HomeDrops.tsx (DropTimeline + pooling counts), DropTab.tsx (rooms/mine)
    CreateRoom/ AddressPicker.tsx, RestaurantSearch.tsx, CartReplaceAck.tsx
    Room/ RoomPage.tsx, MenuList.tsx, MenuItemRow.tsx, MemberLines.tsx, CapMeter.tsx, StickyCartBar.tsx,
          InvitePanel.tsx, SplitRoomDialog.tsx, LockedBanner.tsx
    Checkout/ SyncStep.tsx, CouponPicker.tsx, PaymentMethodPicker.tsx, ConfirmSheet.tsx
    Order/ OrderPage.tsx, PaymentBridge.tsx, CheckingNotice.tsx, TrackingCard.tsx, PickupCodeCard.tsx,
           SplitLedger.tsx, HostVpaForm.tsx
    useRoomState.ts, usePaymentStatus.ts, useTracking.ts (LiveTransport policies)
  features/marshal/ MarshalPage.tsx, QueueList.tsx, HandoverPad.tsx
  components/ RestaurantCard.tsx, VegMarker.tsx, Money.tsx (formats server paise only), NeedsSwiggyLabel.tsx
  routes: /home, /drop, /drop/new, /r/:code, /r/:code/checkout, /orders/:id, /marshal
  e2e/ drop.spec.ts, drop-upi.spec.ts, fixtures/fake.ts (arm/reset helpers)
packages/api-client/                       regenerated
docs/                                      PROGRESS.md, CHANGELOG, runbook (placement unknown, payment unresolved,
                                           cart_changed, host-cart-busy), swiggy-dependencies.md
```

## Order of work (parallel lanes)
**Day 2 morning: contract freeze.** It is done (this plan and `api-contract-m1.md`). Backend stubs every endpoint with the final schemas first, so the frontend can generate the TS client in hour 1.

| Lane | Owner | Tasks, in order |
|---|---|---|
| **A. Swiggy integration** | `mcp-integration-engineer` | A1. Re-record `tools_food.json` input schemas from the live contract. A2. `swiggy/tools/money.py` and `food.py` wrappers with Pydantic `extra="allow"`; parse tests against fixtures. A3. Fake food domain: addresses, 6 fictional restaurants (1 CLOSED, 1 out of radius), menus with veg flags, 1 out-of-stock and 1 variant-required item, stateful carts with replace semantics, coupons (COD-valid, UPI-only, suggested-zero), payment options (with and without `platforms`), place (COD/UPI), payment states, `get_food_orders`, tracking timeline (`FAKE_TRACK_STEP_SECONDS`, default 15). A4. Scenarios: `cart_changed`, `place_timeout_created`, `place_timeout_not_created`, `place_lookup_fails`, `place_rejected_min_order`, `upi_pending_then_paid`, `upi_failed`, `upi_refund_initiated`, `upi_pending_forever`, `upi_requires_confirmation`, `closed_restaurant`. A5. `/_fake/arm`, `/_fake/reset` and the pay page. A6. `retry.py` SAFE_TOOLS update and error copy mapping. |
| **B. Backend** | `backend-engineer` | B1. Models and migrations (campus, drop, core token) plus RLS. B2. `state.py` (ADR 0010) with a table test. B3. `drops.py`, `campus/today`, `drops/{id}`, admin merge, `generate_drops`. B4. `confirmation.py` (ADR 0011). B5. Rooms: create, join, lines, state with lazy lock, lock, cancel, split, `rooms/mine`, `rooms/{code}/menu` (needs A2; use a stub wrapper until it lands). B6. Sync, coupons, payment options. B7. Placement, reconcile and the payment loop (needs A3/A4). B8. Tracking, pickup codes, split, marshal. B9. Commands `lock_due_rooms`, `reconcile_placements`; `purge_expired`, export and delete hooks. B10. OpenAPI, then `pnpm -C packages/api-client generate`. |
| **C. Frontend** | `frontend-engineer` | C1. Client generation and query hooks. Build against MSW handlers from the contract until B lands. C2. HomeDrops with the scooter road countdown. C3. Create room: AddressPicker, RestaurantSearch, cart-replace acknowledgement. C4. RoomPage (menu, lines, CapMeter, StickyCartBar, invite, split dialog, locked banner) with `useRoomState`. C5. Checkout (sync, coupons, payment method, ConfirmSheet with an idempotency key per sheet and the button disabled on tap). C6. OrderPage (CheckingNotice, PaymentBridge, TrackingCard, PickupCodeCard, SplitLedger, HostVpaForm). C7. MarshalPage (mobile-first number pad). C8. `PoweredBySwiggy` placements and NeedsSwiggyLabel. Every async state designed. |
| **D. QA** | `qa-engineer` | D1. Write failing tests from the acceptance checklist on day 2 morning (state table, split properties, token, freezegun windows). D2. Integration tests per fake scenario. D3. Concurrency test for place. D4. Vitest: CapMeter thresholds; hook intervals (room 2500 ms, payment ≥ 5000 from the server, tracking ≥ 10000); Money renders server values. D5. Playwright `drop.spec.ts` (2 contexts: host and member; marshal context) and `drop-upi.spec.ts`; axe; 390 and 1280 viewports. |
| **E. Review and close** | `security-privacy-reviewer`, `code-reviewer`, `design-reviewer`, then `ship-check` | Security focus: token handling, no codes or VPAs in logs, bridge URL allowlist, IDOR on rooms, orders and split, marshal role. Then PROGRESS, CHANGELOG, commit. |
| **F. Live COD (human)** | Team member | After E: one live COD order under ₹1,000 at the campus address, from the UI with `MCP_MODE=live`. Record scrubbed response shapes for `place_food_order`, `get_food_orders` and `track_food_order` into the skill and fixtures. **Claude stops and asks before this step.** |

Dependencies: B5–B8 need A2/A3. The frontend is unblocked by the contract and MSW. D2 needs A4.

## Risks
| Risk | Mitigation |
|---|---|
| Live response field names unknown for `place_food_order` (bridge URL), `check_payment_status` (confirm flag), `get_food_orders` (restaurant, time, total), `track_food_order` statuses, coupon COD validity, and pricing units | Tolerant wrappers. Unknown fields degrade safely: no match means unknown, then reconciliation; unknown COD validity means hidden. Fake defines the shapes. Fixtures are updated from the human-run live COD order (lane F). The UPI live path stays untested until a human does one |
| Each Swiggy call opens a transport (`initialize` round trip). Sync is 3 calls and placement is up to 5 | Accept for M1; measure p95 in M4 (ADR 0005). Never hold DB locks across calls (ADR 0010) |
| 2-day scope is large | Cut order if late: HostVpaForm, then split-room dialog (keep the cap block), then the admin merge UI (keep the service). Never cut tokens, check-then-retry, cap or brand |
| Menu prices drift within the 10 min cache | Sync and confirmation use Swiggy's cart figures. The estimate is labelled "menu prices" |
| Host's Swiggy token expires or is revoked mid-room | Members see "The host needs to reconnect Swiggy". Sync and place return `swiggy-reauth-required` to the host |
| Suggested coupons or `item_total` semantics misread | Explicit mapping tests from fixtures, per live finding 6 |
| Tests on Supabase are slow (ADR 0003) | Keep placement and payment tests on fake-MCP with injected sleep and clock, not wall time |
| Demo-day breaks may be past for the day | `campus/today?date=` is DEBUG only. The host's early lock makes the e2e flow time-independent |

## Open questions
None blocking. Each has a documented default:
1. **Variant or addon items** (non-blocking). Default: disabled in M1 with "Customise in a later version" (ADR 0015).
2. **DJSCE coordinates and radius** (non-blocking). Default: seed approximate public coordinates, `restaurant_radius_m=3000` and `address_match_radius_m=300`. The team verifies in admin.
3. **Real section break times** (non-blocking). Default: demo sections, labelled "Demo data". Real data is entered in admin.
4. **Marshal campus assignment** (non-blocking). Default: the campus of the marshal's section. There is a single campus in the pilot.
5. **Live field names** listed in Risks. These are **blocking only for lane F** (the live COD run), not for fake-mode completion. Before lane F, a team member records read-only sample responses (`get_addresses`, `get_food_cart`, `fetch_food_coupons`, `get_payment_options`, `get_food_orders`, `track_food_order`) from `/mcp`, scrubbed, so the wrappers can be checked.
6. **Swiggy Money** (from the M0 notes). Default: not offered. The spec allows only COD and UPI.
