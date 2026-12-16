# ADR 0017: Bill split in integer paise

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1

## Context
BUILD_PROMPT §6.2:
- Each member pays their items subtotal plus an equal share of (`to_pay` − items subtotal), which covers fees, taxes and discounts.
- Amounts are in paise, and the remainder goes to the host.
- Every money figure in the UI must equal the server value.

The Swiggy cart merges the same item across members into one line, whose `subtotal` may not divide evenly by quantity. Discounts can make `to_pay − items` negative.

## Decision
Pure function `drop/services/split.py::compute_split(snapshot, lines_by_member, host_member_id) -> list[Share]`, using integers only. It runs at → PLACED, from `Order.pricing_snapshot`, which is Swiggy's figures.

1. **Per-member items subtotal from Swiggy figures:**
   - For each Swiggy cart line `(menu_item_id, quantity Q, subtotal S)`, allocate `S` across the members who chose that item, in proportion to their quantities.
   - Use **largest remainder**: `floor(S*q_i/Q)`, then hand out the leftover paise one at a time to the largest fractional parts. Ties go to the host first, then by `member_id`.
   - `items_subtotal_i = Σ allocations`. Σ over members equals Σ `S` = `items_total`.
2. **Extras:**
   - `E = to_pay − items_total`. This is signed and covers fees, taxes and discounts.
   - With `n` members: `base = E // n` (Python floor division, correct for negatives) and `r = E − base*n` (0 ≤ r < n).
   - Each member gets `base`. The **host** gets `base + r`.
3. `amount_due_i = items_subtotal_i + extras_i`.
4. **Fallback** (`rule = "proportional_fallback"`): if any `amount_due_i < 0` (a large discount on a small share), split `to_pay` by largest remainder in proportion to `items_subtotal_i`. If every subtotal is 0, split equally, with the remainder to the host. Then set `extras_i = amount_due_i − items_subtotal_i`.
5. **Invariant (asserted in code and DB):**
   - Σ `amount_due_i == to_pay`.
   - Every `amount_due_i >= 0`.
   - `SplitEntry` checks `amount_due = items_subtotal + extras_signed`.
6. **Ledger:**
   - Each entry moves `due → marked_paid` (the member) and `→ confirmed` (the host). The host's own entry is created `confirmed`.
   - Money never moves through the app.
   - The optional UPI deep link uses the host's voluntarily entered VPA (Fernet at rest), with `am` = `amount_due/100` formatted to exactly 2 decimals from integer arithmetic (`f"{p//100}.{p%100:02d}"`).
7. **Preview** at confirmation (`shares_preview`) uses the same function on the fresh cart. It is labelled a preview; the ledger is fixed at PLACED.

## Alternatives
- **Splitting extras proportionally always.** It is fairer, but it contradicts the spec's equal-share rule. It is kept only as the negative-share fallback.
- **Using our menu prices for item subtotals.** Rejected: it can disagree with Swiggy's `to_pay` and would break the sum invariant.
- **Remainder to the first or last member.** Rejected: the spec says the host.

## Consequences
- Hypothesis property tests over random carts, quantities, members, and positive and negative extras check:
  - the sum is exactly `to_pay`;
  - no share is negative;
  - the host absorbs the remainder within `n−1` paise;
  - the result is deterministic.
- A Vitest test checks that the UI renders the server's `amount_due_paise` with no client arithmetic.
