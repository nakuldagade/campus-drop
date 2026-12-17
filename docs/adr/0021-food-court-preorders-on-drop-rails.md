# ADR 0021: Food-court pre-orders are our own orders on the drop rails

- Status: Accepted
- Date: 2026-12-16
- Milestone: M3

## Context
BUILD_PROMPT §6.4:
- Vendors are configured in admin.
- Pre-orders use pickup slots on the same rails as Campus Drop.
- They are our own orders, not Swiggy orders, and are labelled clearly.

The campus canteen and fest stalls are not on Swiggy. Onboarding them would be a Swiggy-internal capability.

## Decision
1. **Separate models, shared rails.** `FoodCourtVendor`, `FoodCourtItem`, `FestPickupSlot`, `FestPreorder` and `FestPreorderLine` live in the `fest` app (contract M3 §4). They are **not** `drop.GroupRoom` or `Order`, because those are tied to Swiggy handles and the Swiggy state machine.
2. **What "same rails" means:**
   - **Place:** `campus.PickupPoint`. Each vendor and slot references a pickup point; stalls are admin-created pickup points.
   - **Time:** `FestPickupSlot` with capacity and a cut-off of `starts_at − 15 min`. This mirrors a drop window's cut-off idea, without Swiggy timing.
   - **Code:** `campus/services/pickup_codes.py` from M1, with scope `fest-slot:<slot_id>`. 4 digits, HMAC hash plus Fernet ciphertext, unique among `placed` pre-orders in the slot, and the same attempt limit (ADR 0018).
   - **Console:** the M1 marshal console gains a "Fest pre-orders" tab:
     - `GET marshal/queue?kind=fest_preorder&slot_id=`;
     - `POST marshal/handover {kind:"fest_preorder", slot_id, code}` → `collected`.
     - Vendor staff get the `marshal` role in admin.
3. **Money:**
   - Prices are admin-set integer paise.
   - The total is computed server-side from DB prices and capped at ₹1,000 (consistency with drops; our policy).
   - **No payment in app:** "Pay the vendor at pickup."
   - No confirmation token, because no Swiggy order or charge is involved. A clear review step in the UI is enough.
   - `Idempotency-Key` is required on create.
4. **States:** `placed → collected | cancelled`. Cancellation is by the user before the slot cut-off, or by admin. Capacity is released on cancel.
5. **Labelling:**
   - Every food-court screen shows "Fest food court. Not a Swiggy order. Pay the vendor at pickup."
   - **No** "Powered by Swiggy" badge on these screens, so we never imply Swiggy fulfils them.

## Alternatives
- **Reuse `GroupRoom` and `Order` with a "kind" flag.** Rejected: it couples the Swiggy state machine, the token and the payment loop to orders with none of those, and the guards would need many exceptions.
- **Pay in app.** Rejected: we never move money (§6.2 rule, mirrored here), and a payment gateway is out of scope.
- **Group pre-orders.** Deferred: single-user pre-orders cover the fest use case.

## Consequences
- M1 must put `pickup_codes.py` in `campus/services/`, not in `drop/`. The M1 plan does.
- The marshal UI gets a tab switch. The handover endpoint branches on `kind`, so contract M1's `kind` default keeps M1 clients working.
- Tests: slot capacity under concurrency, cut-off, the per-user active limit, the cap, code uniqueness per slot, handover via the console.
- `docs/swiggy-dependencies.md` gains "Campus food-court and canteen vendors on Swiggy".
