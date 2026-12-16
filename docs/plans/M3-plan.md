# M3 C3 Fest Mode: plan

- Status: ready to build after M2 (16 Dec 2026). No review stop (kickoff). Stop for any new dependency and **before any live `book_table` or `place_event_order`** (human-only).
- Branch: `feat/m3-fest`.
- Contract: `docs/api-contract-m3.md`.
- ADRs: 0020, 0021, 0022 (plus reused 0011, 0012, 0016, 0018).

## Scope
**In scope:**
- **Trinity event page:** 17–19 Mar 2027, admin-editable schedule.
- **Passes:**
  - free registration, one per student, idempotent;
  - signed Ed25519 QR (`qrcode.react`);
  - volunteer scanner (`BarcodeDetector` plus typed short code; offline verify).
- **Food court:**
  - admin vendors, items and slots;
  - pre-orders with a pickup code;
  - handover via the marshal console;
  - labelled "Not a Swiggy order".
- **Around campus:**
  - Scenes discover and search, event shows, confirm-gated FREE and UPI-prepaid booking with the payment loop;
  - Dineout search, slots, confirm-gated **FREE-deal** booking;
  - my bookings.
- **"List Trinity on Scenes"** card labelled "Needs Swiggy integration".

**Out of scope:**
- Paid Dineout deals (shown, routed to the Swiggy app).
- `/ops` KPIs and CSV (M4; §6.5 per §12).
- Service-worker offline (M4).
- Group pre-orders.
- In-app payments for the food court.

## Acceptance checklist (BUILD_PROMPT §6.4 plus contract; each maps to a test)
- [ ] The event page shows the admin-edited schedule and registration state. (pytest + Playwright)
- [ ] **Pass registration is idempotent:**
  - the second call returns the same pass with 200;
  - parallel calls create exactly one;
  - capacity is never exceeded;
  - the window is enforced. (pytest concurrency)
- [ ] **QR passes verify offline with a signed token:**
  - Ed25519 sign and verify round trip, tamper, wrong kid, rotation, expiry (pytest);
  - the browser verifier passes the backend vectors (Vitest);
  - Playwright scans an injected QR text with the context **offline**, shows "Valid", then syncs the check-in when back online.
- [ ] The scanner is role-gated (volunteer, marshal or admin). The typed short code works online. Duplicate scans are flagged on-device (offline) and server-side (online). (pytest + Playwright)
- [ ] Food-court pre-order:
  - server-side prices;
  - ₹1,000 cap;
  - slot capacity and cut-off;
  - limit of 3 active;
  - pickup code unique per slot;
  - handover via the marshal console;
  - "Not a Swiggy order" label and **no** Swiggy badge. (pytest + Playwright)
- [ ] Scenes:
  - nearby uses campus coordinates;
  - search is limited to 4;
  - shows list `show_time` passed through verbatim;
  - cart returns the checkout mode;
  - the confirmation token is required;
  - FREE confirms;
  - UPI uses the payment loop at ≥ 5 s with a cap;
  - UNAVAILABLE is not bookable;
  - never COD. (pytest fake + Playwright)
- [ ] **Dineout booking requires a confirm step:**
  - `POST dineout/book` without a valid `dineout_book` token returns 409;
  - the token is bound to slot, deal, guests and price 0;
  - a paid deal returns 422 `dineout-paid-deal-unsupported`. (pytest + Playwright)
- [ ] Placement safety for `book_table` and `place_event_order`:
  - idempotency key;
  - double tap gives one send;
  - ambiguous with an `orderId` resolves by status lookup;
  - ambiguous without one gives `unknown` and no re-send. (pytest scenarios)
- [ ] "Powered by Swiggy" sits next to Scenes and Dineout results, slots, confirmation and status. The concept banner is present. The "List Trinity on Scenes" card is labelled. (Playwright + design review)
- [ ] Playwright `fest.spec.ts` is green in fake mode with axe clean, at 390 and 1280 px.
- [ ] mypy strict, ruff, eslint and tsc are clean. Coverage ≥ 85% on `fest/` services and the new `swiggy/tools`. The TS client is regenerated.

## File tree (new or changed)
```
apps/api/
  core/models.py                        RoleName += volunteer (migration: check constraint)
  campus/services/pickup_codes.py       (from M1) used with scope fest-slot:<id>
  fest/                                 NEW app
    models.py (FestEvent, FestScheduleItem, FestPass, FoodCourtVendor, FoodCourtItem, FestPickupSlot,
               FestPreorder, FestPreorderLine, DineoutBooking, ScenesOrder), migrations/0001_initial.py (+RLS)
    admin.py                            event + inline schedule, vendors + inline items, slots, passes (read-only, revoke action)
    schemas.py, api.py                  fest/*, scenes/*, dineout/*, bookings/me routers
    services/passes.py                  register (idempotent, capacity), sign/verify (Ed25519), check-in
    services/keys.py                    load FEST_PASS_SIGNING_KEYS, public keys
    services/preorders.py               create/cancel, capacity, cap, codes
    services/scenes.py                  nearby, event+shows, cart, confirmation, order, payment, reconcile
    services/dineout.py                 search, slots, confirmation, book, reconcile
    services/payment_scenes.py          adapter on the ADR 0016 loop
    management/commands/fest_keygen.py
    tests/ test_passes.py test_pass_crypto.py test_preorders.py test_scenes.py test_dineout.py
           test_booking_safety.py test_api_*.py, vectors/pass_vectors.json (shared with web)
  drop/services/marshal.py              + kind="fest_preorder" queue and handover
  drop/services/payment.py              extract the generic loop (adapter interface) for food and scenes
  swiggy/tools/dineout.py               search_restaurants_dineout, get_restaurant_details, get_available_slots, book_table,
                                        get_booking_status (create_cart wrapper present but unused in M3)
  swiggy/tools/scenes.py                discover_events, get_events_collection, search_events, get_event_details,
                                        list_event_shows, create_event_cart, get_payment_options, place_event_order,
                                        get_event_booking_status, check_payment_status (if listed)
  campus/services/seed.py               Trinity 2027, schedule, 4 vendors, slots, demo volunteer
  core/management/commands/purge_expired.py, core/services/account.py   retention + export
apps/fake-mcp/
  fixtures/tools_dineout.json, tools_scenes.json   re-recorded from the live contract
  fake_mcp/dineout/, fake_mcp/scenes/   stateful domains + scenarios (ADR 0022)
apps/web/src/features/fest/
  api.ts, FestPage.tsx (event + schedule + register), PassCard.tsx (qrcode.react, short code, holder name)
  scan/ ScannerPage.tsx, useBarcodeDetector.ts, verifyPass.ts (WebCrypto Ed25519), offlineQueue.ts, verifyPass.test.ts
  foodcourt/ VendorList.tsx, PreorderSheet.tsx, MyPreorders.tsx (label, no badge)
  around/ AroundCampus.tsx (tabs Scenes | Dineout), ScenesList.tsx, ScenesEvent.tsx, ScenesCheckout.tsx (confirm + UPI QR/bridge),
          DineoutSearch.tsx, DineoutSlots.tsx, DineoutConfirmSheet.tsx, MyBookings.tsx, ListTrinityOnScenesCard.tsx
features/marshal/ + Fest pre-orders tab
routes: /fest, /fest/pass, /fest/scan, /fest/food, /fest/around, /fest/bookings
e2e: apps/web/e2e/fest.spec.ts
docs/ runbook (pass key rotation/loss, offline scanning), privacy (passes, bookings), swiggy-dependencies, PROGRESS, CHANGELOG
```

## Order of work (parallel lanes)
| Lane | Owner | Tasks, in order |
|---|---|---|
| **A. Swiggy integration** | `mcp-integration-engineer` | A1. Re-record Dineout and Scenes input schemas from the live contract. A2. Wrappers `dineout.py` and `scenes.py` with tolerant models and money conversion. A3. Fake domains: restaurants with FREE and paid deals and 7-day slots; events with FREE, UPI and UNAVAILABLE; payment states. Scenarios `book_timeout_with_order_id`, `book_timeout_no_order_id`, `scenes_upi_pending_then_paid`, `scenes_upi_failed`. A4. Extract the generic payment-loop adapter with the backend. |
| **B. Backend** | `backend-engineer` | B1. `volunteer` role and fest models and migrations. B2. Keys and passes (sign, verify, register, check-in) and `fest_keygen`. B3. Event and pass endpoints and admin. B4. Vendors and pre-orders, plus the marshal `kind` extension. B5. Dineout endpoints (needs A2). B6. Scenes endpoints and payment adapter (needs A2/A4). B7. `bookings/me`, retention, export, seed. B8. OpenAPI and client generation. |
| **C. Frontend** | `frontend-engineer` | C1. FestPage, register and PassCard (QR). C2. ScannerPage: `BarcodeDetector`, typed fallback, WebCrypto verify, offline queue, permission and unsupported states. C3. Food court (label, no badge) and the marshal tab. C4. Around campus: Scenes list, event and checkout (confirm sheet, UPI QR or bridge, status), Dineout search, slots and confirm sheet, my bookings, ListTrinityOnScenes card. C5. Powered-by placement and all async states. |
| **D. QA** | `qa-engineer` | D1. Failing tests first: idempotent registration under concurrency, crypto vectors, confirm-gated Dineout. D2. Booking safety scenarios. D3. Vitest: `verifyPass` with backend vectors, offline queue, scanner states. D4. Playwright `fest.spec.ts`: register → QR → scan (inject text) offline → sync → pre-order → marshal handover → Dineout search → slots → confirm → book → Scenes UPI pending → paid. axe. |
| **E. Close** | reviewers, then `ship-check` | Security: no private key in web, QR payload minimal, role gating, token binding. Design: labels and badges. Then PROGRESS, CHANGELOG, commit. |

Lane B2 (crypto) and C2 (scanner) share `vectors/pass_vectors.json`. Produce it first (B2 day 5 morning) so C2 tests against real vectors.

## Risks
| Risk | Mitigation |
|---|---|
| `BarcodeDetector` missing on iOS Safari and Firefox | Typed short code (online) and pasted QR text. Recommend Android Chrome for volunteers (runbook) |
| WebCrypto Ed25519 missing in older browsers | Detect and fall back to online verify. Show "Online check" state |
| Gate offline for long periods | Verify keys cached; the queue syncs later. The UI states the limits of offline duplicate detection |
| Scenes payment status tool on `/scenes` is not certain (live table lists `get_event_booking_status`) | Adapter picks `check_payment_status` only if listed for the user; otherwise booking status. Fake covers both |
| Live response fields for Dineout and Scenes (deal prices, `orderId` on `book_table`, `upiIntentUrl` scheme) | Tolerant wrappers. Fake defines them. A human live check only if the team chooses (placement is human-only) |
| Signing key not provisioned | `fest_keygen`. Dev settings raise a clear error at pass endpoints, not at boot. Prod refuses to boot |
| One-day milestone | Cut order if late: my-bookings page, then Scenes collections chips, then the offline queue sync UI (keep offline verify). Never cut tokens, idempotency, labels or the Dineout confirm step |

## Open questions
None blocking. Defaults:
1. **Dineout scope:** FREE deals only. **Scenes:** FREE and UPI-prepaid. Both are the defaults set in ADR 0022; the team can expand later (non-blocking).
2. **Volunteer accounts:** created in Django admin with the new `volunteer` role (mirrors D5 for marshals; non-blocking).
3. **QR holder data:** first name only in the QR, full display name on the pass screen (non-blocking).
4. **Trinity schedule content:** demo schedule in seed, labelled demo. Real schedule entered in admin by the team (non-blocking).
5. **Registration window:** default opens at seed time and closes 19 Mar 2027 18:00 IST, capacity 1000. Editable in admin (non-blocking).
