# ADR 0018: Pickup code (4 digits, hashed, attempt-limited)

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1 (drop orders); reused in M3 (fest pre-orders)

## Context
BUILD_PROMPT §6.2:
- After placement, generate a 4-digit pickup code, stored hashed and shown to members.
- The marshal enters the code to mark the handover.

A 4-digit space (10,000) is small, so guessing must be limited. Members need to see the code again on any device, so a one-way hash alone cannot serve display.

## Decision
1. **Generation**, at → PLACED and in the same transaction:
   - `code = f"{secrets.randbelow(10000):04d}"`.
   - **Scope** = `"drop:<drop_id>"`, or `"fest-slot:<slot_id>"` in M3.
   - `pickup_code_hash = HMAC-SHA256(HASH_PEPPER, scope + ":" + code)` (hex).
   - The partial unique index `(drop, pickup_code_hash) WHERE handed_over_at IS NULL` enforces uniqueness among live orders in the drop. On an IntegrityError, regenerate, up to 20 tries, in a savepoint.
   - Codes `0000` and `1234` and four repeated digits are skipped.
2. **Display:**
   - `pickup_code_ct = Fernet(code)` (`swiggy/vault.py` MultiFernet).
   - It is decrypted only for room members, in `GET orders/{id}`, and only while PLACED, TRACKING or AT_POINT.
   - Never in logs, the marshal queue or exports of other users.
   - The hash serves lookup; the ciphertext serves member display. Neither stores the plain code.
3. **Verification** (`POST marshal/handover`):
   - Compute the hash with the drop scope and look up the order among PLACED, TRACKING or AT_POINT in that drop.
   - Return 200 with minimal handover details (host first name, item count, short ref) so the marshal can sanity-check.
4. **Attempt limit:**
   - 10 failed codes per (marshal, drop) per 10 min. The 11th returns 429 `pickup-attempts-exceeded`.
   - Implemented with `core.ratelimit` (group `handover-fail:<drop_id>`), counted only on failure.
   - A failed attempt is audited as `marshal.handover` status `error` (payload-free).
   - The overall endpoint limit is 30/min/user.
5. **After handover**, the code no longer matches (the partial index releases it, and the status filter excludes it). `pickup_code_ct` is wiped 24 h later by `purge_expired`.

## Alternatives
- **Deterministic code from HMAC(order_id).** No storage, but collisions within a drop (birthday risk about 12% at 50 orders) would make the marshal disambiguate.
- **6-digit codes.** Safer, but worse at a busy gate. 4 digits is the spec; drop scoping, the attempt limit and the marshal role keep the risk low.
- **Plain storage.** Rejected by the spec ("stored hashed").

## Consequences
- Tests cover:
  - uniqueness under forced collisions (seeded RNG);
  - the attempt limit;
  - no code in the marshal queue;
  - no code for non-members or before PLACED;
  - the wipe after handover.
- M3 fest pre-orders call the same `campus/services/pickup_codes.py` with scope `fest-slot:<id>`.
