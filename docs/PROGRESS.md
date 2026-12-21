# Progress

| Milestone | Status | Date (IST) | Notes |
|---|---|---|---|
| M0 Foundation | built, gate open | 2026-12-17 | Review findings fixed. See the ship check below. |
| M1 Campus Drop | built, gate open | 2026-12-17 | API, web and fake journeys pass. Live COD order not run (human only). |
| M2 Budget Copilot | built, gate open | 2026-12-17 | 20 eval cases on recorded LLM replies. No live LLM run. |
| M3 Fest Mode | built, gate open | 2026-12-17 | Fake only. Live Dineout and Scenes fields unverified. |
| M4 Hardening + demo | not started | | |
| M5 Deploy + Swiggy staging | not started | | |

## Notes

- 2026-12-20 (deploy config): prepared hosting for the fake-MCP prototype, **not deployed yet** (it needs your Render and Vercel accounts and secrets). `render.yaml` (API plus fake MCP, secrets as blank slots, migrations on start), `apps/web/vercel.json` (SPA, security headers, `/api/v1` proxied to Render so the `SameSite=Lax` session cookie stays same-origin), `scripts/gen-prod-secrets.sh`, and `docs/DEPLOY.md`. One code change: `buildUrl` in `lib/api/client.ts` now resolves a relative `VITE_API_BASE_URL` against the page origin (4 tests). Checked: the API boots under `config.settings.prod` with generated secrets (`check --deploy` shows only the existing CSRF-middleware and HSTS warnings); the web build with `/api/v1` has no localhost URL. Not checked: the Vercel proxy passing `Set-Cookie` and `Host` through, and a real Render boot. Open: sign-in needs real email, and the fake server forgets OAuth clients on restart.
- 2026-12-21 (Vercel full-stack deploy): API and web both run on Vercel (`docs/DEPLOY-VERCEL.md`). The API is one Python function (`apps/api/api/index.py`, 58 MB); the web app proxies `/api/v1` to it. Sign-in email codes, Supabase and `MCP_MODE=live` verified. **Gotcha:** `VITE_API_BASE_URL=/api/v1` must be a Vercel project env var, or the app calls localhost and sign-in shows "offline". Real Swiggy still needs the HTTPS redirect URI registered with Swiggy.
- 2026-12-20 (call panel opt-in): the dev-only **Swiggy calls** panel is now hidden by default. It shows only in a dev build started with `VITE_SHOW_CALL_PANEL=true`, so a plain `pnpm -C apps/web dev` records without it. The check sits inline in `RootLayout`, so the production bundle still strips the panel (0 matches for its text). 4 new tests (hidden by default, hidden for any value but `true`, shown when `true`, hidden outside a dev build); two of them fail on the old code. Checked in a browser signed in: panel present with the switch on, absent with it off. `docs/DEMO.md` and `docs/LIVE-PASS.md` say how to turn it on.
- 2026-12-20 (web bundle split): the main chunk fell from **888 kB to 364 kB** (278 to 116 kB gzipped) and the 500 kB build warning is gone. Every page except the landing page and the auth guard now loads on demand (`lazyPage`, one chunk per route, with the page frame and tabs staying on screen under a skeleton). Two eager imports were also moved out of the first load: the landing page's animated road (framer-motion, about 138 kB) and the sign-in form's Zod and React Hook Form (about 124 kB). Zod's no-eval setting now lives in `lib/zod.ts`, which every schema imports `z` from, so it still runs before any schema and CSP is unaffected. A tab left open across a redeploy reloads once when a page chunk is missing, and shows the error instead of looping. 6 new tests; web 199 unit and 30 Playwright pass.
- 2026-12-19 (duplicate drop windows): fixed. The Fest seed adds a second active pickup point, and `ensure_windows` picked the campus's point by name, so every start time got a second window (Monday showed 12 instead of 6). Now the drop point is the oldest active one and an existing window for a start is reused. 3 tests (2 fail on the old code); API suite 677 passing. Duplicate rows already in a database are not deleted by code (see the runbook).
- 2026-12-19 (live pass kit): added `docs/LIVE-PASS.md`, a human runbook for one real COD order against the real Swiggy MCP, and `manage.py swiggy_live_probe`, a read-only command that prints the field names and types of live responses (never values, only status words) to settle the open `get_food_orders` and tracking questions. Probe tests: 6. **The live pass itself has not been run**: it needs a human OAuth sign-in and a human-placed order.
- 2026-12-19 (dev call panel): a **Swiggy calls** panel in the dev web build lists the signed-in user's Swiggy MCP calls live (server, tool, duration, tries, status), fed by `GET /api/v1/dev/swiggy/calls?since=N`. It records only from `SwiggyClient._record` and only when `DEBUG` is on, keeps the last 200 calls in memory per process, and never stores arguments or results (DPDP). The endpoint is not mounted in production and the panel is gated by `import.meta.env.DEV` (checked: the production bundle has no panel text). Checked in a browser against the fake MCP: one Copilot plan showed 14 calls with full tool names. Tests: 10 API, 8 web. It replaces the terminal-filter workaround in `docs/DEMO.md`.
- 2026-12-19 (end-to-end run, real API + Supabase + fake Swiggy MCP, `MCP_MODE=fake`): the earlier run stopped after COD order and pay-back. This run covered the rest. **Live Swiggy was not run** (needs OAuth by a human; order placement is human-only).
  - PASS, COD: room create, join, lines, lock, sync, confirm, place, track, split (sums to `to_pay`).
  - PASS, UPI: place returns 202 `PENDING_PAYMENT` and the pickup code stays hidden. After the fake pay page settles, the next status check shows `paid` and the order is `PLACED`.
  - PASS, marshal handover: wrong code 400 (`attempts_remaining` counts down), COD and UPI codes hand over, a repeat gives 409 `already-handed-over`. Pay-back: member marks paid, host confirms.
  - PASS, Copilot: plan, chat intent, swap, schedule-lunch into a drop room, all with `mode: "ai"` once the model IDs were fixed (below). Groq fallback verified separately with `openai/gpt-oss-20b`.
  - PASS, Fest: pass issue, forged QR rejected (`bad_signature`), food-court pre-order and handover (wrong 400, right 200, repeat 409), Dineout free table (replay 409), Scenes UPI ticket stays `pending_payment` until paid, then `confirmed`.
  - PASS, checks: fake MCP 120, web Vitest 193, Playwright 30 (these mock the API), web typecheck and lint, ruff, mypy.
  - NOT RUN: API pytest suites (remote database, slow), successful pass check-in (the demo event is March 2027, so `not_yet_valid` is correct today), UPI failed/expired paths, `cart_changed` and ambiguous-placement scenarios, live Dineout and Scenes.
  - Found, config only: the `GEMINI_MODEL` and `GROQ_MODEL` values (`gemini-2.5-flash`, `llama-3.3-70b-versatile`) are retired, so both providers returned 404 and Copilot silently fell back to templates (`mode: "fallback"`). Working IDs: `gemini-3.1-flash-lite`, `openai/gpt-oss-20b`. Done afterwards: `/readyz` now carries a `copilot` section (status plus the last outcome and reason code per provider, in memory, no LLM call, never fails readiness).
  - Found, config only: `django-environ` does not strip inline comments, so `MCP_MODE=fake   # fake | live` was read with the comment. Keep comments on their own line.
  - Behaviour to confirm: `diet: ["veg","jain"]` resolves to `["veg"]` because the first base diet wins. `["jain","veg"]` keeps Jain.
  - Test data left in the dev database: Saturday 01:30 break slots on the DEMO sections, demo rooms and orders for `student2` to `student6`, a Fest pass and pre-order for `student3`, a Dineout booking and a Scenes order.
  - Follow-up run (same day, local Postgres 16, fake MCP, `MCP_MODE=fake`): API pytest suites **669 passed in 29 s** as one run. Order-safety failure paths, over HTTP against the real API:
    - PASS, `cart_changed`: place returns 409 `cart-changed`, room `CART_CHANGED`, no `place_food_order` call. After re-sync and re-confirm it places once; a second place returns 409 `already-placed`.
    - PASS, ambiguous placement: 504 with the order created reconciles through `get_food_orders` with a single send. 504 with nothing created sends once, then retries once. 504 with the lookup also failing returns 202 "checking, don't place again" with a single send, then settles to `PLACED`. A minimum-order rejection (`success:false`) ends `FAILED` with no retry.
    - PASS, UPI failed: room `FAILED`, no pickup code, re-sync works. UPI refund initiated: room `CANCELLED`, no pickup code.
    - PASS, double place: three simultaneous place requests with different idempotency keys gave one `PLACED` order, one `place_food_order` call and two 409 `placement-in-progress`.
    - PASS, `upi_pending_forever` (armed before `place_food_order`, as the fake requires): pending at 6 s, `unresolved` at the 5 min cap after 51 polls, exactly one `confirm_order`, room stays `PENDING_PAYMENT`, no `placed_at`, no pickup code, copy "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice." Matches ADR 0016. A first run armed it after placing and scoped to `check_payment_status`, so the fake's `confirm_order` settled the payment and the order went `PLACED`; that was a setup error, not an app fault. Open live question: what real `confirm_order` returns for an unpaid UPI order.
    - Test-harness traps, not app bugs: resetting the fake restarts its order counter, so ids collide with orders already stored (`drop_order_swiggy_id_uniq`); a half-used armed fault carries into the next test; `/_fake/reset` drops registered OAuth clients while the API keeps its client row.
  - Still NOT RUN: successful pass check-in, UPI expired, live Swiggy (all domains).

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

## Ship check, M0 to M3 (2026-12-17 IST)
| Check | Result | Evidence |
|---|---|---|
| ruff, mypy --strict | PASS | 254 files |
| API tests | PASS, in separate groups | core, swiggy, campus, config: 472. drop, copilot, fest: 191 of 192, the one failure (an outdated expectation) fixed and its file rerun. Not rerun as one suite; coverage not measured on the final tree |
| Fake MCP tests | PASS | 120 |
| Web typecheck, lint, Vitest, build | PASS | 191 tests; main chunk over 500 kB |
| Playwright with axe (mocked API) | PASS | 30 of 30 |
| gitleaks | PASS | 100 commits, no leaks |
| Bundle strings | PASS | none of the forbidden strings |
| Code, security, design reviews | Done | Critical, high and main medium findings fixed |
| Content security policy in a browser | PASS (2026-12-18) | Inline styles allowed (ADR 0023); 28 journeys on the production build with no violations. The 2 dev-only tools page journeys don't exist in that build. nginx itself not run |
| Journeys against the real API and fake MCP together | NOT RUN | Web tests mock `/api/v1` |
| Lighthouse | NOT RUN | |
| Metrics, rollout plan, runbook per Swiggy error class | NOT DONE | M4 |
| Live COD order | NOT RUN | Human only. Needs a saved campus address in the Swiggy app |

### Known issues
- A UPI payment left unresolved keeps the host's cart locked for other rooms.
- From the security review, still open: non-atomic handover rate limit; pickup codes kept until the room is deleted for orders never handed over; pass verification not scoped to one event; a deleted account's placed pre-orders do not free slot capacity.
- From the design review, still open: cart bar style, landing icons, two loading layouts, rating pill.
- To verify live: `get_food_orders` and `check_payment_status` field names, `client_id` on refresh, confirm and cart tools being safe to retry, Dineout and Scenes response fields.

### End-to-end run against the fake MCP (2026-12-18, partial)
Real web app, API and fake Swiggy server together. This replaces the "NOT RUN" row above.
- Passed: sign-in, Swiggy connect, room create, join, lock, sync, COD placement, pay-back confirm.
- Not run: marshal handover, UPI, Copilot, Fest pass and pre-order, table and event booking.
- Fixed (merged in PR 1): demo emails rejected by the dev sign-in form; CORS blocked
  `Idempotency-Key`; database connections exhausted (ADR 0024); no redirect after placing;
  a host locking the room could drop their own last add.
- CI passes on GitHub, including the whole API test suite in one run.
- Open: the Django admin has no static file serving in production.

### Next
1. Finish the end-to-end journeys listed as not run.
2. M4 hardening (includes admin static files).
3. Human-run live COD order.
