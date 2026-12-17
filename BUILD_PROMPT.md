# BUILD PROMPT: Campus Drop by INNOVENTORS (Team INNOVENTORS, DJSCE)

> Paste everything below the line into Claude Code, started at the repository root that holds this kit's `CLAUDE.md` and `.claude/` folder.
> Begin in **plan mode**, so Claude Code proposes the plan and you approve it before any code is written.

---

## 0. Your role and how to work

You are the lead engineer for **Campus Drop by INNOVENTORS**, a student product built on Swiggy's MCP servers. The app name in the UI is "Campus Drop by INNOVENTORS". "Swiggy Campus" is only the name of the concept in the pitch deck to Swiggy, and never appears as the app's name. Treat it as a feature that will **ship to real students**, not a throwaway prototype. Every piece of code must be production quality: typed, tested, observable, secure, accessible and documented.

How you work:
- Read `CLAUDE.md` and every skill in `.claude/skills/` before planning. They are binding.
- Delegate to the subagents in `.claude/agents/`, matching each task to the agent's description. Run independent work (for example backend endpoints and frontend screens built against an agreed OpenAPI contract) in parallel.
- Work milestone by milestone (section 12). At the end of each milestone:
  - run the `ship-check` skill,
  - update `docs/PROGRESS.md`,
  - write a short changelog entry,
  - stop for human review.
- Use the AskUserQuestion tool when a decision is the team's to make. Section 14 lists the known open decisions, each with a default. Always ask at the "STOP AND ASK" checkpoints marked below.
- Record every architectural decision as an ADR in `docs/adr/NNNN-title.md`.
- Never claim something works without running it. Show test output.

## 1. Product context (why this exists)

Team INNOVENTORS (3 B.Tech students, SVKM DJSCE, Mumbai) is entering **Swiggy's Food for Thought Challenge 2.0**.
- Submission deadline: **22 Dec 2026**.
- Deliverables: a 5-slide deck and a demo video. The video is worth 30% of the score and is judged on "Swiggy MCP usage" and feasibility.
- The proposal is pitched to Swiggy as **"Swiggy Campus"**; the app built here is **Campus Drop by INNOVENTORS**. It is one product with three modules, built in priority order C1 > C2 > C3.

Campus facts, as reported by the team:
- About 5,000 students, roughly 1 in 6 living in PGs.
- College starts at 8:00 am, with **one 1-hour break whose time differs by section**.
- The campus has **3 gates**. Riders wait at **gates 1 and 2** and are stopped there, so students walk out mid-break to collect.
- The canteen is outsourced.
- Trinity fest runs **17–19 Mar 2027**. About 1,000 attendees get **free passes, handed out offline**.
- Term test 1 is in February.

The three modules:

| Module | Purpose | Business logic |
|---|---|---|
| **C1 Campus Drop** (core) | Group ordering into **drops timed to each section's break**. One **pickup point at gate 1**, a 4-digit pickup code, a gate-marshal console and an automatic bill split. | Several orders per rider trip lowers delivery cost per order. Pooling pays for itself from 2 orders per trip. |
| **C2 Budget Copilot** (AI) | Plans a week of meals within a budget and diet (veg, Jain, high-protein). It builds carts from **live Swiggy menus** and drops weekday lunches into Campus Drop slots. It **never orders without explicit confirmation**. | Planned weekly frequency and better-targeted coupons. |
| **C3 Fest Mode** | Trinity pass registration with a QR pass, food-court pre-orders, nearby Swiggy Scenes events and post-fest Dineout tables. | Acquire about 1,000 students at one event and retain 25% after 30 days. |

## 2. Non-negotiables

1. **Every Swiggy MCP call, LLM call and third-party API call runs on the backend.**
   - The browser talks only to our Django API.
   - No Swiggy token, LLM key or DB credential ever reaches the frontend bundle, logs or git.
   - The hooks in `.claude/settings.json` enforce this. Do not work around them.
2. **Never place a Swiggy order, booking or ticket purchase without explicit user confirmation** of the exact items and total, in the UI. This is Swiggy's rule.
   - Implement it with a **signed confirmation token**: the server hashes items, total and expiry. `place` rejects a stale or mismatched token.
3. **Order placement is never blindly retried.** This covers `place_food_order`, `checkout`, `book_table` and `place_event_order`.
   - Use check-then-retry: wait 2–5 s, call `get_food_orders`, and retry only if the order definitely does not exist.
4. **Swiggy limits are enforced in code, with clear UX:**
   - The cart cap is **₹1,000**. If a group goes over it, split into two carts with two hosts.
   - **One restaurant per cart.**
   - **No scheduled delivery in v1.** Drop timing is ours. Placement happens when the host taps confirm at the cut-off.
   - Payment is COD or UPI. Never ask for a UPI ID.
   - Poll tracking **no more than once every 10 s**.
5. **Brand compliance** (Swiggy brand guidelines):
   - Show "Powered by Swiggy" with the square logo **near results, cart, confirmation and tracking**. A footer alone does not count.
   - Never recolour or distort the logo.
   - No "official", "certified" or endorsement claims.
   - A persistent "Concept by Team INNOVENTORS for Swiggy Food for Thought 2.0. Not an official Swiggy app" label appears in the app shell.
6. **DPDP Act compliance.** Swiggy is the Data Fiduciary and we are a Data Processor.
   - Use Swiggy data only for the user's immediate task.
   - Analytics requires explicit opt-in.
   - Hash user identifiers at rest. Log only correlation IDs, tool name, duration and status, never payloads.
   - Provide data export and data deletion.
   - Send the LLM only minimal fields: item names, prices and diet flags. Never send addresses, order IDs or other identifiers.
7. **Money is stored as integer paise.** Never use floats for money.
8. **The repository stays private.** The challenge forbids public posting without Swiggy's approval.

## 3. Tech stack (decided)

| Layer | Choice |
|---|---|
| Frontend | React 19 + TypeScript (strict) + Vite. React Router, TanStack Query, Zustand (UI-only state), Tailwind CSS + shadcn/ui (Radix primitives), Framer Motion, React Hook Form + Zod, `qrcode.react`, `openapi-typescript` (typed client generated from the backend OpenAPI) |
| Backend | Python 3.12, Django 5 + **Django Ninja** (async endpoints, Pydantic schemas, OpenAPI), `mcp` Python SDK (Streamable HTTP client), httpx, LangGraph for the Copilot, `cryptography` (Fernet), structlog, django-ratelimit, `qrcode` |
| Database | **Supabase Postgres**, used as managed Postgres through Django's ORM and migrations. The browser never talks to Supabase. |
| LLM | Provider interface with **Gemini (free tier)** and **Groq (free tier)**. Order and model names come from env. Fallback on errors or 429. |
| Live updates | Short polling through TanStack Query (2–3 s on the room screen), behind a transport interface. It works on serverless hosts and can be swapped for SSE later. |
| Tooling | `uv` (Python), `pnpm` (JS), ruff + mypy, ESLint + Prettier, pytest + pytest-django + respx, Vitest + React Testing Library + MSW, Playwright, Docker Compose, GitHub Actions, gitleaks |
| Hosting | **Localhost first**: required for the 22 Dec video, and Swiggy allows localhost without approval. Later: frontend on **Vercel**, backend in a Docker container (Render, Railway or Fly) or Vercel Python with documented limits. Write an ADR comparing the options. |

**STOP AND ASK** before adding any dependency not listed here. Give a one-line justification.

## 4. Repository layout

```
/ (monorepo, private)
├─ CLAUDE.md  BUILD_PROMPT.md  .claude/  .mcp.json
├─ apps/
│  ├─ api/                 # Django project "config" + apps below
│  │  ├─ config/           # settings (base/dev/prod), urls, asgi
│  │  ├─ core/             # users, auth (email OTP), roles, audit, privacy
│  │  ├─ swiggy/           # OAuth (DCR + PKCE), token vault, MCP client, typed tool wrappers, errors, retry
│  │  ├─ campus/           # campus, gates, pickup points, sections, break slots, drop windows
│  │  ├─ drop/             # group rooms, cart lines, order state machine, pickup codes, split ledger, marshal
│  │  ├─ copilot/          # LLM providers, LangGraph planner, ranking, plans
│  │  ├─ fest/             # events, passes, food-court vendors, preorders, scenes + dineout proxies
│  │  ├─ ops/              # KPI queries, analytics (consented only)
│  │  └─ tests/            # unit, integration (fake MCP), contract
│  ├─ web/                 # React app
│  │  └─ src/{app,routes,features/{drop,copilot,fest,auth,marshal,ops},components/ui,design,lib/api}
│  └─ fake-mcp/            # local MCP server mimicking Swiggy tool names/shapes for dev, CI and tests
├─ packages/api-client/    # generated TS types from OpenAPI
├─ infra/                  # docker-compose.yml, Dockerfiles, render/vercel configs
├─ docs/                   # PROGRESS.md, adr/, api.md, runbook.md, DEMO.md, privacy.md, design-system.md
└─ .github/workflows/      # ci.yml (lint, typecheck, test, build, gitleaks)
```

## 5. Swiggy MCP integration contract

Read the `swiggy-mcp-integration` skill first. It is the source of truth.

- **Servers** (Streamable HTTP, `Authorization: Bearer <token>`):
  - `https://mcp.swiggy.com/food`
  - `/im`
  - `/dineout`
  - `/scenes`
- **OAuth 2.1 + PKCE (S256)**, done by the backend:
  - Discovery: `/.well-known/oauth-authorization-server`.
  - Register the client once with **Dynamic Client Registration** (`POST /auth/register`) and store the `client_id`.
  - Authorize at `GET /auth/authorize` (phone + OTP happens on Swiggy's page).
  - The callback hits our backend at `http://localhost:8000/api/v1/auth/swiggy/callback`, which must match exactly. The code is single-use and expires in 120 s.
  - Exchange the code at `POST /auth/token` with a JSON body.
  - Store access and refresh tokens **Fernet-encrypted** in Postgres.
  - Refresh when 60 s or less remain. Refresh tokens rotate, so persist the newest.
- **Error branches:**
  - 401 or JSON-RPC -32001: refresh, then rebuild the transport.
  - 419: full re-authorization.
  - 403: scope problem.
  - 429 or -32000: honour `Retry-After` (default 30 s).
  - 5xx or -32603: retriable.
  - Other 4xx: not retriable.
- **Retries** for reads and cart mutations only:
  - Exponential backoff from a 500 ms base, doubling, with up to 30% jitter.
  - At most 4 attempts and a 30 s wall-clock budget.
- **Tool discovery:** call `tools/list` per server at startup, cache it for 10 min, and validate arguments against each tool's JSON Schema. Typed Pydantic wrappers (tolerant, `extra="allow"`) cover every tool we use.
- **Observability:** a correlation ID on every call, plus structured logs with tool, hashed user, duration and status.
- **Food order journey** (from Swiggy's recipe):
  1. `get_addresses`, or `create_address` for "SVKM DJSCE Gate 1" after the user confirms.
  2. `search_restaurants(addressId, query)` and keep only `OPEN` restaurants.
  3. `get_restaurant_menu` (paginated) or `search_menu`, keeping `inStock` items.
  4. `update_food_cart(addressId, restaurantId, restaurantName, cartItems[{menu_item_id, quantity}])`.
  5. Optionally `fetch_food_coupons` then `apply_food_coupon`.
  6. `get_food_cart` and read `data.pricing.to_pay`.
  7. **Confirm** with the user.
  8. `place_food_order(addressId, paymentMethod: "Cash" | "UPI", generateUPIQR: true)`.
  9. For UPI, poll `check_payment_status(paasId, orderId, addressId, cartId, lat, lng)` at `pollingIntervalInMs` until `maxTimeToPollForInMs`. Then `confirm_order` if the status is still pending at the cap.
  10. `track_food_order(orderId)`.
- **UPI on our web app** follows the headless path: show Swiggy's `data.bridgeUrl`, which opens a QR or app-launch page, and run the status loop on our backend. Handle each terminal status (`success`/`paid`, `failed`, `cancelled`, `cart_changed`, `refund-initiated`) exactly as the skill describes.
- **`MCP_MODE=fake|live`.** The fake MCP server in `apps/fake-mcp` serves identical tool names and shapes from fixtures. Fixtures are recorded from `tools/list` plus scrubbed sample responses, and fixture restaurants are clearly fictional. CI and all automated tests run in fake mode only.

**STOP AND ASK** before the first `live` call of any order-placement tool. A human places the real order themselves.

## 6. Feature specification and acceptance criteria

### 6.1 Identity and onboarding
- **App sign-in:** passwordless email OTP restricted to allowed college domains (`COLLEGE_EMAIL_DOMAINS`). For the pilot this is **`svkmmumbai.onmicrosoft.com`**, the SVKM Microsoft 365 tenant domain. It verifies the user is an SVKM student; the section they pick (which belongs to a campus) places them at DJSCE.
  - Match the domain case-insensitively, on the exact part after `@`; subdomains don't count.
  - Keep it a comma-separated list so the SVKM cluster can be added later.
  - Show "Use your SVKM college email" as the field hint.
  - "Sign in with Microsoft" (Entra ID OAuth, single tenant) is a possible later upgrade; note it in an ADR but do not build it in M0.
- **Profile:**
  - Display name.
  - **Section**, which sets the break time.
  - Diet preferences: veg, Jain, eggetarian, non-veg, high-protein.
  - Consent toggles: essential (always on) and analytics (opt-in).
- **Connect Swiggy:** the OAuth flow above. Required for anyone who **hosts** an order, uses the Copilot on live menus, or books Dineout or Scenes. Members who only join a room do **not** need Swiggy.
- **AC:** a user can sign in, set a section, connect Swiggy, see "Connected" with an expiry, disconnect (revoking via `POST /auth/logout`), and delete their account, which cascades to all derived data.

### 6.2 C1 Campus Drop
- **Admin setup (Django admin):**
  - Campus DJSCE.
  - Gates 1–3, with the pickup point at gate 1.
  - Sections, each with weekday break windows.
  - Restaurants allowlisted by search radius.
  - Marshal users.
- **Drop windows:** for each distinct break start time today, create a drop.
  - Delivery target is **break start + 5 min**.
  - Cut-off is **35 min before** the delivery target.
  - Sections that share a break share the drop.
  - Admin can merge neighbouring windows.
- **Home screen:** today's drop timeline for my section, with a countdown to cut-off and how many orders are already in this drop (the pooling signal).
- **Group room:**
  - The host picks a restaurant (only `OPEN` ones, with veg/non-veg markers, rating and ETA as returned).
  - A share link or invite code lets friends join.
  - Each member adds items, with live updates by polling.
  - Per-member subtotals are shown.
  - The **₹1,000 cap meter** warns at 80% and blocks above 100%, offering to split into a second room.
- **At cut-off:** the room locks automatically, and the server pushes the merged cart to the host's Swiggy cart (`update_food_cart`).
  - Show live pricing from `get_food_cart`.
  - Show the best applicable coupon from `fetch_food_coupons`. Student Rewards offers appear as Swiggy returns them; never invent discounts.
  - Show the payment options.
- **Confirm screen:** lists every item, each member's share, fees and `to_pay`. The host taps "Confirm and place", which issues a signed confirmation token, and the server places the order.
- **Payment:**
  - COD.
  - UPI via the bridge URL with a status loop.
  - Every terminal status is handled with clear copy.
- **After placement:**
  - Tracking polls no faster than every 10 s and shows the ETA text.
  - Generate a **4-digit pickup code**, stored hashed, shown to members.
- **Marshal console** (`/marshal`, role-gated, mobile-first):
  - A queue of incoming orders for the current drop at the gate 1 point.
  - Enter the code to mark an order handed over, with a timestamp.
- **Bill split:**
  - Each member pays their items subtotal plus an equal share of (to_pay − items subtotal), which covers fees, taxes and discounts.
  - Amounts are in paise; the remainder goes to the host.
  - The ledger shows due, marked paid and confirmed by host.
  - An optional UPI deep link (`upi://pay?...`) uses a VPA the **host enters voluntarily**, encrypted at rest. The app never moves money itself.
- **Pooling (concept):**
  - The drop manifest shows all orders landing in the same window at the same point.
  - Rider batching is a Swiggy-internal capability. Label it "Requires Swiggy dispatch integration" and never fake it as live.
- **AC:**
  - Full journey in fake mode, tested end to end in Playwright.
  - In live mode, a human-run COD order under ₹1,000 tracks to completion.
  - Double-tapping "place" cannot create two orders.
  - A stale cart yields `cart_changed` handling.
  - Every money figure in the UI equals the server value.

### 6.3 C2 Budget Copilot
- **Input form plus chat:** weekly budget (₹), diet tags, meals (weekday lunch at college, dinner at PG), area.
- **LangGraph flow:**
  1. `parse_constraints` (LLM).
  2. `retrieve`: backend tools wrapping `search_restaurants`, `search_menu` and `get_restaurant_menu` with the user's token.
  3. `rank`: **deterministic Python code** handling price, diet and variety, not the LLM.
  4. `compose`: the LLM writes only the explanation text.
  5. `validate`: a code check that the sum is at or under budget and every price came from a tool.
  6. `present`.
- **Diet tags:**
  - Veg uses the menu's veg flag.
  - Jain and high-protein are **heuristic** labels: Jain excludes onion, garlic and root-vegetable keywords; high-protein looks for paneer, egg, chicken, dal, soya and similar.
  - Show them as "likely" with a disclaimer. Never state nutrition facts.
- **Actions:**
  - Swap an item, which re-prices through the tools.
  - "Add Monday lunch to my section's drop", which creates or joins a room.
  - Weekly spend against budget.
  - Never auto-order.
- **Model policy:**
  - Gemini first, then Groq on error or 429. Model IDs come from env.
  - Cap at 30 turns per user per day.
  - Cache menus for 10 min.
  - Send only item names, prices and diet flags to the LLM.
- **AC:**
  - A plan's total is always at or under budget.
  - No price appears that was not returned by a tool, verified by an automated check.
  - The planner degrades gracefully when both providers fail.
  - There is an evaluation set of 20 prompts in `apps/api/copilot/evals/`.

### 6.4 C3 Fest Mode
- **Trinity event page** (17–19 Mar 2027, with an admin-editable schedule):
  - **Free pass registration** with one pass per verified student.
  - A **signed QR pass** with a gate scanner view for volunteers.
- **Food-court pre-order:**
  - Vendors are configured in admin.
  - Pre-orders use pickup slots on the same rails as Campus Drop.
  - These are our own orders, not Swiggy orders, and are labelled clearly.
- **"Around campus" tab:**
  - Live Scenes events via `discover_events` and `search_events`.
  - Dineout via `search_restaurants_dineout` and `get_available_slots`.
  - `book_table` and `place_event_order` require the confirmation-token flow. Scenes is prepaid only.
- **"List Trinity on Scenes"** is shown as a Swiggy-internal dependency, not faked.
- **AC:** pass registration is idempotent, QR passes verify offline with a signed token, and Dineout booking requires a confirm step.

### 6.5 Ops and pilot metrics (`/ops`, admin only, consented data only)
- Orders per drop window, on-time-to-slot % (handover timestamp against delivery target) and repeat users per week.
- Copilot plan-to-order conversion and Fest passes registered.
- CSV export.

## 7. UX and visual design

Read the `swiggy-brand-ui` skill.
- **Look and feel:** familiar to a Swiggy app user and close to the Builders Club site (`https://mcp.swiggy.com/builders/`), so the concept feels like a natural extension of Swiggy.
  - Use Swiggy orange (`#FC8019`) as the primary colour and charcoal (`#3D4152`) for ink.
  - Light warm-grey backgrounds and rounded cards with soft shadows.
  - Restaurant cards with rating pills, standard veg and non-veg markers and a sticky "View cart" bar.
  - A mobile bottom tab bar (Home, Drop, Copilot, Fest, Profile).
  - The scooter motif and a drop-countdown progress road.
- **Identity stays distinct**, per Swiggy's brand rules:
  - Our own app wordmark: **"Campus Drop"**, with "by INNOVENTORS" as a smaller line or suffix. It is designed in our type and does not imitate Swiggy's logo.
  - A free font (Plus Jakarta Sans or Inter). **Do not bundle Swiggy's proprietary fonts** or copy their images or illustrations.
  - The Swiggy logo appears only inside the "Powered by Swiggy" badge.
- **Public landing page** (`/`) in the Builders Club style: hero, how it works, the three modules and the team. It is the first thing judges see.
- **Mobile-first:** 360–430 px is the primary width; desktop is responsive with a centred column.
- **Accessibility:** WCAG 2.2 AA, visible focus, 44 px touch targets, reduced-motion support, every async state designed (skeletons, empty, error, offline).
- **Copy:** plain English, rupees as "₹", Indian number formatting (`₹1,25,000`), times in IST.

## 8. Backend API surface (`/api/v1`, Django Ninja, OpenAPI at `/api/docs`)

| Area | Endpoints |
|---|---|
| auth and me | `POST auth/email/start`, `POST auth/email/verify`, `POST auth/logout`, `GET me`, `PATCH me`, `GET me/export`, `DELETE me` |
| swiggy | `GET swiggy/connect` (returns authorize URL), `GET auth/swiggy/callback`, `GET swiggy/status`, `POST swiggy/disconnect` |
| campus | `GET campus/today`, `GET campus/sections`, `GET drops/{id}` |
| discovery | `GET restaurants?q=`, `GET restaurants/{id}/menu?page=`, `GET menu/search?q=` |
| rooms | `POST rooms`, `GET rooms/{code}`, `POST rooms/{code}/join`, `PUT rooms/{code}/lines`, `GET rooms/{code}/state?since=`, `POST rooms/{code}/lock`, `POST rooms/{code}/sync`, `GET rooms/{code}/coupons`, `POST rooms/{code}/coupon`, `GET rooms/{code}/payment-options`, `POST rooms/{code}/confirmation`, `POST rooms/{code}/place` |
| orders | `GET orders/{id}`, `GET orders/{id}/payment-status`, `GET orders/{id}/track`, `GET orders/{id}/split`, `POST orders/{id}/split/{memberId}/mark-paid` |
| marshal | `GET marshal/queue`, `POST marshal/handover` |
| copilot | `POST copilot/plan`, `POST copilot/chat`, `GET copilot/plans/current`, `POST copilot/plans/{id}/items/{itemId}/swap`, `POST copilot/plans/{id}/schedule-lunch` |
| fest | `GET fest/events/{slug}`, `POST fest/events/{slug}/pass`, `GET fest/passes/me`, `POST fest/passes/verify`, `GET fest/vendors`, `POST fest/preorders`, `GET scenes/nearby`, `GET dineout/search`, `GET dineout/{id}/slots`, `POST dineout/confirmation`, `POST dineout/book` |
| ops | `GET ops/kpis`, `GET ops/kpis.csv` |
| health | `GET healthz`, `GET readyz` |

Conventions:
- Errors use RFC 7807 problem+json with a `correlation_id`.
- Requests are idempotent where possible, honouring an `Idempotency-Key` header on POSTs that create things.
- Mutating endpoints are rate-limited.
- Session cookie auth uses `HttpOnly`, `Secure` in prod and `SameSite=Lax`, plus CSRF.
- CORS allows only `FRONTEND_ORIGIN`.

## 9. Data model (Postgres, Django ORM; all money is in paise)

| Area | Models |
|---|---|
| Identity | `User`, `Role`, `Consent` |
| Swiggy auth | `SwiggyOAuthClient` (singleton `client_id` and `redirect_uri`), `SwiggyConnection` (user, Fernet-encrypted tokens, `expires_at`, scope, `revoked_at`) |
| Campus | `Campus`, `Gate`, `PickupPoint`, `Section`, `BreakSlot` (section, weekday, start, end), `DropWindow` (campus, pickup point, date, `delivery_target`, `cutoff_at`, status) |
| Drop | `GroupRoom` (host, drop, `restaurant_id`, `restaurant_name`, `address_id`, `invite_code`, status, version), `RoomMember`, `CartLine` (`menu_item_id`, name, `unit_price_paise`, qty, `is_veg`) |
| Orders | `Order` (room, `swiggy_order_id`, `paas_id`, `cart_id`, `payment_method`, status, `pricing_snapshot`, `pickup_code_hash`, `eta_text`, `handed_over_at`), `SplitEntry` |
| Copilot | `CopilotPlan`, `CopilotPlanItem`. Chat messages are minimised and expire after 7 days. |
| Fest | `FestEvent`, `FestPass` (signed token), `FoodCourtVendor`, `FestPreorder` |
| Audit | `AuditEvent` (`correlation_id`, tool, `hashed_user`, `duration_ms`, status; no payloads) |

The order state machine (enforced in one service with explicit transitions and DB-level guards):

`DRAFT → LOCKED → SYNCED → AWAITING_CONFIRM → PLACING → PENDING_PAYMENT → PLACED → TRACKING → AT_POINT → HANDED_OVER`

Side exits are `FAILED`, `CANCELLED` and `CART_CHANGED`.

## 10. Security, privacy and reliability

- Secrets live only in env. `.env.example` is committed; `.env` never is (enforced by hooks and gitleaks).
- Use Fernet key rotation (`FERNET_KEYS` as a comma-separated list).
- Hash Swiggy user identifiers with an HMAC (`HASH_PEPPER`).
- Apply OWASP ASVS L1 basics: input validation, output encoding, rate limits, secure headers, and no open redirects (OAuth `state` is checked and stored server-side).
- Every LLM output is treated as untrusted. Tool arguments are validated by schema, and prices are re-read from tools before display.
- `docs/runbook.md` documents what to do for each Swiggy error class, a refresh-token storm, LLM provider outage and DB outage.
- `docs/privacy.md` lists the DPDP mapping: data inventory, purpose, retention, deletion path and cross-border LLM note.
  - Production use of Gemini or Groq, which run inference outside India, needs a DPA with Swiggy.
  - This is flagged in the README.

## 11. Quality gates (Definition of Done for every task)

- Linting and type checks:
  - Backend: `ruff`, `mypy --strict`.
  - Frontend: `eslint`, `tsc --noEmit`.
- Tests:
  - Backend: pytest, at least 85% coverage on `swiggy/`, `drop/` and `copilot/` services.
  - Frontend: Vitest for hooks and components.
  - Playwright end-to-end tests for the three journeys in fake mode.
- Every new endpoint is in OpenAPI and the TS client has been regenerated.
- Accessibility check with axe (via Playwright) on key screens, with no serious violations.
- Mobile Lighthouse: performance at least 85, accessibility at least 95.
- Docs updated: `PROGRESS.md`, an ADR if a decision was made, and the runbook if a failure mode was added.
- The `ship-check` skill passes.

## 12. Milestones

Today is 15 Dec; the deadline is 22 Dec. Build the demo-critical path first, at full quality.

| # | Day | Scope | Exit criteria |
|---|---|---|---|
| M0 | 1 | Monorepo scaffold, Docker Compose (api + web + fake-mcp), CI, design tokens and app shell, landing page skeleton, email-OTP auth, Swiggy OAuth (DCR + PKCE) on localhost, `tools/list` explorer page (dev-only) | You can sign in, connect Swiggy and see the live tool list from all four servers |
| M1 | 2–3 | **C1 Campus Drop** end to end: sections and breaks, drops, rooms, shared cart, cap meter, sync, coupons, confirmation token, place (COD and UPI bridge), tracking, pickup code, marshal console, split ledger | Playwright journey green in fake mode, plus one human-run live COD order |
| M2 | 4 | **C2 Budget Copilot**: providers, LangGraph, ranking, plan UI, swap, schedule-lunch-into-drop, evals | Eval set passes; every price is tool-sourced |
| M3 | 5 | **C3 Fest Mode**: Trinity page, passes and QR, food-court pre-order, Scenes nearby, Dineout search, slots and confirm-gated booking | Playwright journey green |
| M4 | 6 | Hardening: error states, a11y, performance, runbook, privacy docs, `/ops` KPIs, demo seed data, `docs/DEMO.md` with a 3-minute video script that shows tool calls in a dev side panel (dev builds only) | `ship-check` green; demo rehearsal recorded |
| M5 | after 22 Dec | Deploy: Vercel (web), container host (api), HTTPS redirect URI registered with builders@swiggy.in, staging access, 48 h green, then production access request | Public staging URL works end to end |

## 13. Workflow for Claude Code

1. Plan mode first: produce the M0 plan, file tree, ADR list and risks. Wait for approval.
2. Start each milestone by writing tests and the acceptance checklist, then build.
3. Use agents:
   - `architect` for plans and ADRs.
   - `mcp-integration-engineer` for everything under `apps/api/swiggy` and `apps/fake-mcp`.
   - `backend-engineer` and `frontend-engineer` in parallel against the OpenAPI contract.
   - `copilot-ai-engineer` for C2.
   - `qa-engineer` for tests.
   - `design-reviewer`, `security-privacy-reviewer` and `code-reviewer` before closing each milestone.
   - `devops-release` for CI, Docker and deploy.
   - `docs-writer` for docs.
4. Commit small, conventional commits on feature branches. Never commit to `main` directly or force-push.
5. When blocked by Swiggy-side limits (scheduling, shared carts, dispatch batching, Scenes listing, student pricing), **do not fake it**. Build the UX, label it as needing Swiggy-internal support, and log it in `docs/swiggy-dependencies.md`. That list goes on the deck's Execution slide.

## 14. Open decisions (use the default unless the team says otherwise; ask at the first relevant checkpoint)

| ID | Decision | Default |
|---|---|---|
| D1 | College email domains allowed for sign-in | **Decided:** `svkmmumbai.onmicrosoft.com`. Dev also allows `example.edu` for seeded demo users. |
| D2 | App wordmark in the UI | **Decided:** "Campus Drop by INNOVENTORS", with the concept banner. The Swiggy logo appears only in the "Powered by Swiggy" badge. |
| D3 | Backend host for the public demo | Render or Railway container. Vercel Python is optional, with documented limits (function timeouts against the ~19 s payment long-poll). |
| D4 | Email OTP sender | Console backend in dev; a free-tier SMTP or transactional provider in prod |
| D5 | Marshal accounts | Created by admin in Django admin |

## 15. References (read before building)

- Builders Club: https://mcp.swiggy.com/builders/ and the docs index at https://mcp.swiggy.com/builders/llms.txt
- Authentication: https://mcp.swiggy.com/builders/docs/start/authenticate.md
- MCP SDK connection: https://mcp.swiggy.com/builders/docs/build/connect-with-mcp-sdk.md
- Order-food recipe: https://mcp.swiggy.com/builders/docs/build/recipes/order-food.md
- Pay with UPI: https://mcp.swiggy.com/builders/docs/build/recipes/pay-with-upi.md
- Ship to production: https://mcp.swiggy.com/builders/docs/build/ship-to-production.md
- Errors: https://mcp.swiggy.com/builders/docs/reference/errors.md
- Brand guidelines: https://mcp.swiggy.com/builders/docs/operate/brand-guidelines.md
- Data and compliance: https://mcp.swiggy.com/builders/docs/operate/data-and-compliance.md
- Tool reference: https://mcp.swiggy.com/builders/docs/reference/index.md

When a fact here conflicts with the live docs or `tools/list`, **the live source wins**. Update the skill and note it in `PROGRESS.md`.
