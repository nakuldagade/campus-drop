# ADR 0016: UPI payment status loop (instant check, our cadence, single confirm)

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1 (food); the shape is reused for Scenes in M3
- Supersedes: the "~19 s long-poll" assumption in ADR 0007 and the skill

## Context
Live finding 1:
- `check_payment_status` returns **instantly**; it is not a long-poll.
- We poll it ourselves, no faster than every 5 s, with a 5-minute wall-clock cap.
- On a terminal status (SUCCESS/PAID or FAILED), the call itself settles the order.
- `confirm_order` is called only when the response asks for it, or once at the cap while still PENDING.
- **Never** call `confirm_order` on FAILED or REFUND-INITIATED.

Live finding 2: the place response carries `orderId`, `paasId`, `cartId` and optionally `lat`/`lng`. Echo `orderId`, `addressId` and `cartId`, and `lat`/`lng` only if returned.

## Decision
1. **Frontend-driven, request-scoped loop:**
   - `GET orders/{id}/payment-status` performs **at most one** `check_payment_status` per request.
   - It performs none if `now − last_payment_check_at < 5 s`; in that case it returns the cached `PaymentOut` with `next_poll_after_ms = remaining`.
   - The client (`usePaymentStatus`) polls exactly at `next_poll_after_ms`, which is never below 5000.
   - No background task.
2. **Arguments:**
   - `paasId`, `orderId` and `addressId` (from the room).
   - `cartId`.
   - `lat` and `lng` **only** if stored from the place response, echoed byte-for-byte as strings.
   - The `finalize` argument is not used.
3. **Status mapping and room transitions:**

   | Swiggy status | `payment_state` | Room | `confirm_order`? | Copy |
   |---|---|---|---|---|
   | SUCCESS / PAID | paid | → PLACED (pickup code, split) | Only if the response explicitly asks | "Payment received. Order placed." |
   | PENDING (before cap) | pending | stays PENDING_PAYMENT | Only if the response explicitly asks (at most once) | "Waiting for your UPI payment." |
   | PENDING at cap (`now >= payment_deadline_at`) | then re-check | — | **Once** (`confirm_order_called_at` guards it), then one `check_payment_status` | — |
   | still PENDING after that | unresolved | stays PENDING_PAYMENT; polling stops | never again | "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice." |
   | FAILED | failed | → FAILED | **Never** | "Payment failed. No order was placed. You can try again." (re-sync, then re-confirm) |
   | REFUND-INITIATED | refund_initiated | → CANCELLED | **Never** | "Payment refunded by Swiggy. No order was placed." |
   | cancelled | cancelled | → CANCELLED | Never | "Order cancelled. If you paid, Swiggy will refund you." |
   | cart_changed | cart_changed | → CART_CHANGED | Never | "Your cart changed before payment. Review and place again." |

   - The response field that "asks for confirmation" is **to confirm against live**. The wrapper exposes `requires_confirmation: bool`, parsed from the recorded live field. The fake uses `requiresConfirmation`.
   - `confirm_order` is idempotent (live) and is classed `safe` for retries in `swiggy/retry.py`.
4. **Deadline:**
   - `payment_deadline_at = accepted_at + min(300 s, maxTimeToPollForInMs if returned)`.
   - `pollingIntervalInMs`, if returned, raises our interval, never lowers it: `next = max(5000, pollingIntervalInMs)`.
5. **`bridge_url`:**
   - It is returned once in the place response and in `PaymentOut` while the payment is pending.
   - It must be `https` with a host ending in `.swiggy.com` in live mode, or the fake base in fake mode. Otherwise it is set to `null` and the UI says "Open the Swiggy app to pay."
   - It is wiped on terminal states.
6. **"Check again" after unresolved:** one extra `check_payment_status`, at most 1 per 30 s, from the order screen. It never calls `confirm_order` again.
7. **Never present PENDING_PAYMENT as placed.** Pickup codes and splits exist only from PLACED.

## Alternatives
- **Server background loop (asyncio task or thread).** Rejected: it dies with the request on serverless hosts and needs a worker locally.
- **Calling `confirm_order` after every PENDING.** Rejected by live guidance.
- **Polling at 2–3 s.** Rejected: live guidance sets the floor at 5 s.

## Consequences
- Fake scenarios:
  - `upi_pending_then_paid`: paid after N checks.
  - `upi_failed`.
  - `upi_refund_initiated`.
  - `upi_pending_forever`: exercises the cap, `confirm_order` exactly once, and unresolved.
  - `upi_requires_confirmation`.
- Tests assert:
  - `confirm_order` is called once at most;
  - `confirm_order` is never called on FAILED or REFUND-INITIATED;
  - the cached response holds under 5 s.
- `swiggy/retry.py` gains `confirm_order`, `create_cart` and `create_event_cart` in `SAFE_TOOLS`. The cart creates are idempotent in effect: a retry yields a fresh `cartKey` and charges nothing.
- ADR 0007's "long-poll" wording is superseded. Its "one upstream call per request" rule stands.
