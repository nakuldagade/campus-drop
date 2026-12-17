# ADR 0006: Retry and error-mapping policy

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
Two live Builders Club pages disagree:
- **Errors reference:** up to **5 retries**, delays capped at **8 s**.
- **Ship to production:** **4 attempts**, delays **500 / 1000 / 2000 / 4000 ms** with **30% jitter**, and a **30 s wall-clock** budget.

Other findings (M0 plan items 2 and 3):
- 403 and 419 appear only in the authenticate troubleshooting table.
- The errors page also lists JSON-RPC `-32003` (forbidden).
- HTTP 200 with `success:false` is a terminal domain failure, with the envelope `{success:false, error:{message, reportId, reportHint}}`.
- The envelope has no symbolic error code, so we branch on HTTP / JSON-RPC status.

BUILD_PROMPT §2.3 forbids blind retries of placement.

## Decision

### Retry budget (safe classes only)
- **At most 4 attempts in total** (1 initial plus 3 retries) and a **30 s wall-clock budget** that includes call time. This is the stricter of the two pages.
- Delay before retry *k* is `500 ms × 2^(k-1)`, multiplied by a uniform jitter factor in `[0.7, 1.3]`: about 500, 1000 and 2000 ms.
  - The documented 4000 ms step would only apply to a fifth attempt, which we do not make.
  - Which page is authoritative is **to confirm with Swiggy**; we revisit if they say 5.
- A retry is skipped, and the last error raised, if the next delay plus a 10 s per-call timeout would exceed the remaining budget.
- Retry classes are declared per wrapper as `retry_class` (`"safe"` or `"never"`):
  - **safe:** reads (`get_*`, `search_*`, `discover_*`, `list_*`, `fetch_*`, `track_food_order`, `check_payment_status`) and absolute-state cart mutations (`update_food_cart`, `flush_food_cart`, `apply_food_coupon`).
  - **never:** placement tools `place_food_order`, `checkout`, `book_table`, `place_event_order`.
  - `tools/list` is safe.

### Error mapping (`swiggy/errors.py`)

| Upstream condition | Domain error | Action | Our API problem type (HTTP) |
|---|---|---|---|
| HTTP 401 or JSON-RPC `-32001` | `SwiggyAuthExpired` | Refresh **once**, rebuild the transport (ADR 0005), retry once. If it fails again, raise `SwiggyReauthRequired` | `swiggy-reauth-required` (409) |
| HTTP 419 | `SwiggySessionRevoked` | Full re-authorization (phone + OTP). Wipe tokens, set `revoked_at` | `swiggy-reauth-required` (409) |
| Refresh returns `invalid_grant` | `SwiggyReauthRequired` | No retry. Wipe tokens | `swiggy-reauth-required` (409) |
| HTTP 403 or JSON-RPC `-32003` | `SwiggyScopeError` | Re-authorize with full scopes. No retry | `swiggy-scope-insufficient` (409) |
| HTTP 429 or JSON-RPC `-32000` | `SwiggyRateLimited(retry_after)` | Honour `Retry-After` (default **30 s**). Sleep **instead of** backoff, never in addition. Only if it fits the remaining budget; otherwise raise | `swiggy-rate-limited` (503 + `Retry-After`) |
| HTTP 5xx, JSON-RPC `-32603`, timeout, transport failure | `SwiggyUpstreamError` | Retriable for **safe** classes only | `swiggy-upstream-error` (502), or `swiggy-timeout` (504) when the budget is exhausted |
| HTTP 400 with "Invalid…" / "Missing…" message, and any other 4xx | `SwiggyClientError` | Not retriable. Logged as our defect (args passed jsonschema yet were rejected) | `swiggy-request-rejected` (502) |
| Local jsonschema failure | `SwiggyClientError` | No upstream call | `swiggy-request-rejected` (502) |
| Required tool missing from `tools/list` | `SwiggyToolUnavailable` | No call. Loud error log | `swiggy-tool-unavailable` (503) |
| HTTP 200 with `isError: true` or `success:false` | `SwiggyToolError(message, report_id)` | **Terminal domain failure, never retried.** Known messages map to copy (restaurant closed, minimum order not met, coupon needs online payment) | `swiggy-tool-error` (422) with mapped `detail` |

Rules:
- The refresh-once path is shared across classes and does not consume a backoff attempt.
- A 401 after a successful refresh is terminal (`SwiggyReauthRequired`).
- Problem responses never include upstream payloads, messages verbatim, tokens or `reportHint`. The `reportId` may be shown as a support reference.

### Placement (never auto-retried)
Placement calls are made exactly once per confirmation token. Recovery depends on the outcome:
- **Definite rejection** (403/-32003, 419, 429/-32000, other 4xx, `isError`/`success:false`): surface the error. The user must re-confirm, which issues a new token if the old one expired.
- **Ambiguous outcome** (timeout, transport failure, 5xx, -32603, or 401/-32001 after which we refresh): **check-then-retry**.
  1. Wait a uniform random 2–5 s.
  2. Call the server's order-lookup read (food: `get_food_orders`; Dineout: `get_booking_status`; Instamart and Scenes equivalents **to confirm against live**).
  3. If a matching order exists, adopt it.
  4. If it **definitely** does not exist, re-send **once**.
  5. If the lookup fails or is inconclusive, do not re-send. Leave the room in `PLACING` and show "We're checking your order".
  - The match criteria (cart id, restaurant, `to_pay`, created after the attempt start) are **to confirm against live** in M1.
- Concurrency guard (M1): a row lock on the room plus the transition `AWAITING_CONFIRM → PLACING`. A second request while in `PLACING` gets 409.

## Alternatives
- **Errors page (5 retries, 8 s cap).** Rejected as the default: it is looser, and the stricter budget keeps request latency bounded for serverless hosts (ADR 0008).
- **Retry 401 on placement by simply re-sending.** Rejected: we cannot prove the first attempt did not reach order creation, so it goes through check-then-retry.
- **Stacking Retry-After with backoff.** Rejected, per the skill: it overshoots the budget.
- **Treating `success:false` as retriable.** Rejected: it is a domain decision by Swiggy (closed, minimum order and so on), not a transient fault.

## Consequences
- `retry.py` is a pure function of (class, error, attempt, elapsed, rng, clock), which makes it unit-testable with an injected clock and RNG. Hypothesis property tests: never more than 4 attempts, never over 30 s, never any retry for the `never` class.
- The fake MCP scenarios `rate_limited`, `token_expired` and `server_error` drive the integration tests for each branch.
- The runbook gets one section per error class (ship-check §2).
- If Swiggy confirms the 5-retry policy, only constants change.
