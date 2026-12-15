# Progress

| Milestone | Status | Date (IST) | Notes |
|---|---|---|---|
| M0 Foundation | in progress | 2026-12-15 | Plan approved. ADRs 0001–0008 and `docs/api-contract-m0.md` written (architect). Retry policy fixed at 4 attempts / 30 s pending Swiggy confirmation. DCR, token and logout bodies to confirm against live. Contract adds `GET auth/csrf`. |
| M1 Campus Drop | not started | | |
| M2 Budget Copilot | not started | | |
| M3 Fest Mode | not started | | |
| M4 Hardening + demo | not started | | |
| M5 Deploy + Swiggy staging | not started | | |

## Notes

- 2026-12-15 (mcp-integration): `apps/api/swiggy` (OAuth DCR + PKCE, Fernet vault, refresh with row lock, MCP client, retry, per-user tools/list registry, endpoints) and `apps/fake-mcp` (4 mounts, fake OAuth, scenarios) built. Fixtures are PROVISIONAL from the public tool reference; re-record from live `tools/list`. Live docs differ from the skill (skill updated): tool lists per server; `success:false` with HTTP 200 is a terminal tool error; DCR and logout bodies undocumented; token examples omit `client_id`; refresh response has no `scope`; errors page says 5 retries / 8 s cap vs ship page 4 / 30 s (we use 4 / 30 s, ADR 0006); Python docs show mcp v1 API while we run mcp 2.3. Open for M1: `check_payment_status` long-polls ~19 s vs our 10 s per-call timeout; check-then-retry lookups are get_food_orders / get_orders (IM) / get_booking_status / get_event_booking_status.
