# Progress

| Milestone | Status | Date (IST) | Notes |
|---|---|---|---|
| M0 Foundation | in progress | 2026-12-15 | Plan approved. ADRs 0001–0008 and `docs/api-contract-m0.md` written (architect). Retry policy fixed at 4 attempts / 30 s pending Swiggy confirmation. DCR, token and logout bodies to confirm against live. Contract adds `GET auth/csrf`. |
| M1 Campus Drop | planned | 2026-12-16 | `docs/plans/M1-plan.md`, `docs/api-contract-m1.md`, ADRs 0010–0018 (architect). |
| M2 Budget Copilot | planned | 2026-12-16 | `docs/plans/M2-plan.md`, `docs/api-contract-m2.md`, ADR 0019 (architect). |
| M3 Fest Mode | planned | 2026-12-16 | `docs/plans/M3-plan.md`, `docs/api-contract-m3.md`, ADRs 0020–0022 (architect). |
| M4 Hardening + demo | not started | | |
| M5 Deploy + Swiggy staging | not started | | |

## Notes

- 2026-12-17 (mcp-integration, lane A): fake MCP and the `swiggy/tools` wrappers aligned with the 2026-12-16 live tools and samples.
  - Fixtures for Food, Dineout and Scenes now carry the live input schemas (per-tool `_provenance`); Instamart stays provisional. The fake is stateful per user with the lane A scenarios, `/_fake/arm`, `/_fake/reset` and a fake pay page.
  - Wrappers: `swiggy/tools/{money,food,payments,dineout,scenes,flows}.py` (API in the swiggy-mcp-integration skill). `flows.py` holds model-free check-then-retry, payment-step and tracking-throttle helpers for Dineout/Scenes and the Copilot; Food placement uses `drop/services/placement.py`.
  - M0 review fixes: bounded refresh under the row lock (2 attempts, 2.5 s each, 6 s budget), `client_id` sent on refresh (to verify live), fake refresh TTL, audit `error_class` fix, single-flight `tools/list`. Client merges `structuredContent` with the text JSON (live Dineout slots are structured-only). `confirm_order`, `create_cart` and `create_event_cart` are in the safe retry set.
  - Open: live field names for `get_food_orders` (placedAt, total) and `check_payment_status` (confirm flag), Dineout `get_payment_options` args, live tracking statuses.

- 2026-12-16 (architect): M1–M3 planned against the live tool contract.
  - The payment loop is now instant-check, polled at ≥ 5 s with a 5 min cap and a single `confirm_order` (ADR 0016). This supersedes the long-poll note below.
  - The ₹1,000 cap is recorded as our policy, not a Swiggy limit.
  - Room sync is flush-first, using a saved campus address (no `create_address`).
  - The state machine lives on `GroupRoom.status`; `Order` rows are placement attempts (ADR 0010).
  - Contract additions: `swiggy/addresses`, `rooms/mine`, `rooms/{code}/menu`, `rooms/{code}/cancel`, `orders/{id}/split/host-vpa`, `fest/preorders/me`, the `scenes/*` booking flow and `bookings/me`.
  - `retry.py` to add `confirm_order`, `create_cart` and `create_event_cart` to the safe set.
  - New role `volunteer` in M3.
  - `docs/swiggy-dependencies.md` rewritten.

- 2026-12-15 (mcp-integration): `apps/api/swiggy` (OAuth DCR + PKCE, Fernet vault, refresh with row lock, MCP client, retry, per-user tools/list registry, endpoints) and `apps/fake-mcp` (4 mounts, fake OAuth, scenarios) built. Fixtures are PROVISIONAL from the public tool reference; re-record from live `tools/list`. Live docs differ from the skill (skill updated): tool lists per server; `success:false` with HTTP 200 is a terminal tool error; DCR and logout bodies undocumented; token examples omit `client_id`; refresh response has no `scope`; errors page says 5 retries / 8 s cap vs ship page 4 / 30 s (we use 4 / 30 s, ADR 0006); Python docs show mcp v1 API while we run mcp 2.3. Open for M1: `check_payment_status` long-polls ~19 s vs our 10 s per-call timeout; check-then-retry lookups are get_food_orders / get_orders (IM) / get_booking_status / get_event_booking_status.

- M3 backend (Fest Mode): new `apps/api/fest` app (passes, food court, Scenes and Dineout booking, bookings, export and retention, seed). Contract differences are listed at the end of `docs/api.md`. Open: web UI, client regeneration, live Dineout and Scenes field names.
