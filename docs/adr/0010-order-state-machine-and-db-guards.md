# ADR 0010: Order state machine and DB-level guards

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1

## Context
BUILD_PROMPT §9 defines one lifecycle:

`DRAFT → LOCKED → SYNCED → AWAITING_CONFIRM → PLACING → PENDING_PAYMENT → PLACED → TRACKING → AT_POINT → HANDED_OVER`

It has the side exits `FAILED`, `CANCELLED` and `CART_CHANGED`, and it must be "enforced in one service with explicit transitions and DB-level guards".

Several actors write concurrently:
- members editing lines;
- lazy and command-driven cut-off locks;
- the host syncing and placing (double taps);
- payment and tracking polls;
- marshals.

§9 also lists a `status` on both `GroupRoom` and `Order`. Two independently writable status columns would be two sources of truth.

## Decision
1. **One status column: `GroupRoom.status`.** It holds the whole §9 lifecycle.
   - `Order` rows are **placement attempts**. They carry Swiggy handles, the pricing snapshot, the pickup code and tracking fields, plus `placement_outcome` and `payment_state` (sub-states of PLACING and PENDING_PAYMENT).
   - The API exposes `room_status` everywhere. §9's `Order.status` is realised this way, and the contract records it.
2. **One service** (`drop/services/state.py`) owns every write to `status`:
   ```
   transition(room_id, *, to, expected_from: set[RoomStatus], actor, mutate: Callable | None) -> GroupRoom
   ```
   - It runs inside `transaction.atomic()` with `select_for_update()` on the room row.
   - It checks that `room.status in expected_from` and that `(from, to)` is in `ALLOWED`. Otherwise it raises `RoomStateConflict` (409 with `current_status` and `version`).
   - It applies `mutate`, increments `version` and appends a `RoomStatusEvent`. Self-loops (for example a SYNCED re-sync) increment the version and log no event.
   - Nothing else may assign `status`. A unit test greps the code base for `.status =` on rooms outside this module.
3. **Allowed transitions**:

   | From | To |
   |---|---|
   | DRAFT | LOCKED (host or cut-off), CANCELLED |
   | LOCKED | SYNCED, CANCELLED |
   | SYNCED | SYNCED (coupon, re-sync), AWAITING_CONFIRM, LOCKED (host reduces lines), CANCELLED |
   | AWAITING_CONFIRM | PLACING, SYNCED (coupon, re-sync, price changed), LOCKED, CANCELLED |
   | PLACING | PLACED (COD accepted or adopted), PENDING_PAYMENT (UPI accepted or adopted), FAILED (definite rejection, or reconcile window expired), CART_CHANGED (pre-place re-read differs, or Swiggy says cart changed), SYNCED (only if `Order.send_count == 0`, meaning nothing was sent, for example the cart re-read failed upstream) |
   | PENDING_PAYMENT | PLACED (SUCCESS/PAID), FAILED (FAILED), CANCELLED (cancelled or REFUND-INITIATED), CART_CHANGED |
   | PLACED | TRACKING, AT_POINT, HANDED_OVER, CANCELLED (tracking reports cancelled) |
   | TRACKING | AT_POINT, HANDED_OVER, CANCELLED |
   | AT_POINT | HANDED_OVER |
   | CART_CHANGED | SYNCED (re-sync), LOCKED (host reduces), CANCELLED |
   | FAILED | SYNCED (re-sync, then re-confirm), LOCKED, CANCELLED |
   | HANDED_OVER, CANCELLED | terminal |

   - The marshal may hand over from PLACED, TRACKING or AT_POINT, because tracking can lag the physical arrival.
   - PENDING_PAYMENT is **never** rendered as placed.
4. **Side effects bound to transitions**, all in the same transaction:
   - → LOCKED sets `locked_at`.
   - → SYNCED stores the snapshot and supersedes tokens.
   - → PLACING creates the `Order` attempt with `is_current=true`, and marks the previous attempt `is_current=false, placement_outcome=superseded`.
   - → PLACED sets `placed_at`, issues the pickup code (ADR 0018) and creates the split entries (ADR 0017).
   - → terminal payment states wipe the echo fields.
5. **DB-level guards** (contract §5), which hold even if a bug bypasses the service:
   - Check constraint on status values.
   - `locked_at` must be present outside DRAFT and CANCELLED.
   - `synced_to_pay_paise` must be present in SYNCED, AWAITING_CONFIRM and PLACING.
   - Partial unique indexes:
     - one non-cancelled room per (host, drop);
     - one cart-holding room per host;
     - one current `Order` per room;
     - unique `swiggy_order_id`;
     - unique live pickup code per drop.
   - `Order.to_pay_paise <= 100000` and `send_count <= 2`.
6. **Upstream calls never run while the row lock is held.** Each flow commits a transition first, for example → PLACING, then calls Swiggy, then commits the outcome in a second short transaction with an expected-from check.

## Alternatives
- **Separate room and order status machines.** Rejected: two machines must be kept consistent across tables, and the spec asks for one.
- **django-fsm or another state library.** Rejected: it is a new dependency, and the table plus one function is small and fully testable.
- **Postgres trigger enforcing transitions.** Rejected for now: it duplicates logic in SQL, and the migrations are harder to review. The check constraints and partial uniques give the critical guarantees.
- **Optimistic concurrency only (version compare-and-set).** Rejected for transitions: `select_for_update` gives simpler failure semantics. The version is still used for `If-Match` on lines.

## Consequences
- QA writes a table-driven test over all 13×13 pairs: allowed pairs succeed and every other pair raises.
- A concurrency test fires two `place` calls with `asyncio.gather` and expects exactly one `Order` with `send_count >= 1`.
- `RoomStatusEvent` gives M4 the timestamps for "on-time-to-slot" without logging payloads.
- An attempt history (`Order.seq`) supports CART_CHANGED and FAILED re-placement without losing earlier Swiggy order ids. This matters for check-then-retry matching.
