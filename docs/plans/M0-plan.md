# M0 Foundation: plan for approval

Status: **DRAFT, awaiting team approval.** No feature code has been written yet.
Branch: `feat/m0-foundation` (baseline kit committed on `main` as `f42231c`).

## Exit criteria (BUILD_PROMPT §12)
You can sign in with a college email OTP, connect Swiggy (OAuth DCR + PKCE on localhost), and see the live `tools/list` from all four servers on a dev-only explorer page.

## Decisions already taken by the team (15 Dec)
| Topic | Decision |
|---|---|
| Git | Local repo only, no remote yet. Feature branches; baseline on `main`. |
| App DB | Supabase from day one (`DATABASE_URL` pooler, `DIRECT_DATABASE_URL` for migrations). You fill `.env`; Claude cannot read it. |
| Test DB | Supabase via the direct connection (pytest-django creates/drops `test_*` databases). |
| Tooling | pnpm 12.29.0 (corepack, user dir) and gitleaks 8.30.1 (winget) installed. Python 3.12 via uv. |
| Tool schemas | You sign in to the four Swiggy servers via `/mcp`; Claude reads `tools/list` only (hook blocks order/pay/book tools). |
| Swiggy logo | Take it from the brand-guidelines page (see open question Q1). |
| Sections | Clearly labelled demo data (6 sections, staggered breaks); real data entered in admin later. |
| Team section | Paridhi Jain (team leader), Dhruv Sanghavi (member), Nakul Dagade (member). |
| Swiggy logo | Official square SVG downloaded by the team from Swiggy's Builders Club brand-guidelines page (confirmed 15 Dec), stored unmodified at `apps/web/src/assets/brand/swiggy-square.svg`. |
| Email OTP sender (D4) | Dev uses Gmail SMTP (`smtp.gmail.com`) with a team member's address, set in local `.env`. |
| Plan approval | Plan and dependency list approved by the team on 15 Dec 2026. |

## Live-docs findings that change or sharpen the kit (live source wins)
1. **Retries:** two pages disagree (errors page: up to 5 retries, 8 s cap; ship-to-production: 4 attempts, 500/1000/2000/4000 ms, 30 s wall clock). Plan: keep the kit's 4 attempts / 30 s, the stricter of the two. ADR 0006.
2. **403 / 419** appear only in the authenticate troubleshooting table; the errors page also lists JSON-RPC `-32003` (forbidden). Map `-32003` → `SwiggyScopeError` too.
3. **`success:false` at HTTP 200** is a terminal domain failure, not retriable. Error envelope `{success:false, error:{message, reportId, reportHint}}`. Read `structuredContent` first, fall back to the first content block.
4. **Token lifetimes:** access token 5 days; refresh example returns 30 days. We always store `expires_in` from each response (never assume). Refresh token currently equals the new access token; we still persist both.
5. **Refresh body** may include optional `user_id`; token requests show no `client_id`. DCR request/response bodies and the logout body are **not documented**: will be confirmed against the live server during M0 and written back into the skill.
6. **Authorize example uses `scope=mcp:tools`;** our env asks for `mcp:tools mcp:resources mcp:prompts` (both valid).
7. **`tools/list` is per user** and may omit or add tools: never hard-code; fail loudly if a tool we depend on is missing.
8. **Brand:** logo 32×32 (min 24), text 16 px (min 14), gap ≥ 8, clear space ≥ 8, 20% corner radius, logo marked decorative with "Powered by Swiggy" as the label. Page offers official PNG/SVG downloads but their URLs were not machine-readable.
9. **Data residency:** Swiggy runs in Mumbai with a Singapore failover. Recorded in `docs/privacy.md` later.
10. **Swiggy Money** is mentioned in a Sept 2026 blog as a payment option. The spec says COD/UPI only. Question for M1 (not M0).

## File tree after M0
```
apps/
  api/                     pyproject.toml (uv, py3.12), manage.py
    config/settings/{base,dev,prod,test}.py  urls.py  asgi.py  api.py (NinjaAPI + problem+json handlers)
    core/       models (User, Role, Consent, EmailOTP, IdempotencyRecord, AuditEvent), services/{otp,auth,consent}.py,
                middleware (correlation id, security headers), logging (structlog + redaction), api.py, schemas.py, admin.py, tests/
    swiggy/     models (SwiggyOAuthClient, SwiggyConnection, OAuthState), vault.py (MultiFernet), hashing.py,
                oauth.py (discovery, DCR, PKCE, exchange, refresh, logout), client.py (Streamable HTTP, rebuild-on-refresh),
                errors.py, retry.py, registry.py (tools/list cache 10 min + jsonschema), api.py, tests/
    campus/     models only (Campus, Gate, PickupPoint, Section, BreakSlot) + admin + seed_demo (needed for section pick)
  fake-mcp/                pyproject.toml, server.py (FastMCP, 4 mounts /food /im /dineout /scenes on :8765),
                           oauth.py (fake /.well-known, /auth/register|authorize|token|logout), fixtures/tools_*.json (recorded, scrubbed)
  web/                     Vite + React 19 + TS strict, Tailwind + shadcn/ui
    src/app (router, providers, AppShell with ConceptBanner + BottomTabs), src/design/tokens.css,
    src/components/ui (PoweredBySwiggy, EmptyState, ErrorState, Skeleton, OfflineBanner),
    src/routes/{landing, signin, profile, dev/tools}, src/features/auth, src/lib/api, e2e/auth.spec.ts
packages/api-client/       openapi-typescript generated types
infra/                     docker-compose.yml (api, web, fake-mcp; no DB because Supabase), Dockerfile.api, Dockerfile.web, Dockerfile.fake-mcp
.github/workflows/ci.yml   lint, typecheck, test-api, test-web, build, gitleaks (+ bundle-string check)
docs/                      adr/, PROGRESS.md, CHANGELOG.md, api.md, runbook.md (stub sections), design-system.md
```
Out of M0 (later milestones): drop/, copilot/, fest/, ops/ apps; marshal; DropWindow.

## API endpoints in M0
`POST auth/email/start`, `POST auth/email/verify`, `POST auth/logout`, `GET/PATCH me`, `GET me/export`, `DELETE me`,
`GET campus/sections`, `GET swiggy/connect`, `GET auth/swiggy/callback`, `GET swiggy/status`, `POST swiggy/disconnect`,
`GET dev/swiggy/tools` (dev-only, 404 in prod), `GET healthz`, `GET readyz`.

## Order of work (agents)
1. `architect`: ADRs 0001–0008 + OpenAPI contract for the endpoints above.
2. In parallel, against that contract:
   - `devops-release`: scaffold monorepo, pnpm workspace, uv projects, Docker Compose, CI.
   - `mcp-integration-engineer`: `apps/api/swiggy` + `apps/fake-mcp` (fixtures recorded from your `/mcp` session).
   - `backend-engineer`: `config`, `core`, `campus` models + email OTP auth + me/export/delete.
   - `frontend-engineer`: tokens, app shell, landing skeleton, sign-in, profile, Connect Swiggy, dev tools page.
3. `qa-engineer`: pytest (OAuth flow vs fake, OTP limits, domain matching, vault rotation, error mapping, retry policy), Vitest, Playwright `auth.spec.ts` + axe.
4. Reviews: `security-privacy-reviewer`, `code-reviewer`, `design-reviewer`. Then `ship-check`, PROGRESS.md, changelog, **stop for your review**.
5. Manual (you): connect real Swiggy on localhost and confirm the explorer lists the live tools of all four servers.

## ADRs to write in M0
0001 Monorepo layout and tooling · 0002 Session-cookie auth with email OTP (and Entra ID as later upgrade) · 0003 Supabase connections: pooler vs direct, test DB on Supabase · 0004 Swiggy OAuth: DCR, PKCE, server-side state, token vault + Fernet rotation · 0005 MCP client: transport rebuild, tools/list registry, fake/live parity · 0006 Retry and error-mapping policy (doc discrepancy resolved) · 0007 Live updates by short polling behind a transport interface · 0008 Hosting options (localhost now; Render/Railway vs Vercel Python).

## Dependencies needing your approval (not named in BUILD_PROMPT §3)
The spec says STOP AND ASK before adding these. All are standard and most are already referenced by the kit's skills.
| Package | Why |
|---|---|
| `psycopg[binary]` | Postgres driver for Django (no Postgres access without one) |
| `uvicorn` | ASGI server to run async Django in Docker/production |
| `django-environ` | Env-based settings (named in django-ninja-api skill) |
| `django-cors-headers` | CORS limited to `FRONTEND_ORIGIN` (named in skill) |
| `jsonschema` | Validate tool args against `tools/list` schemas (named in skill) |
| `pytest-asyncio`, `pytest-cov`, `factory-boy`, `freezegun`, `hypothesis` | Test tooling named in testing-qa skill |
| `django-stubs`, `types-*` | `mypy --strict` on Django |
| `react-router` | Listed in §3 (confirming the v7 package) |
| `@axe-core/playwright` | a11y gate named in testing-qa skill |
| `@fontsource-variable/plus-jakarta-sans` | Self-hosted free font (no Google Fonts call from the browser) |
| `lucide-react`, `class-variance-authority`, `clsx`, `tailwind-merge` | Standard shadcn/ui dependencies |

## Risks
| Risk | Mitigation |
|---|---|
| Tests on Supabase: slow, need network, CI needs a Supabase secret, parallel runs collide | Unique test DB name per run; CI secret `TEST_DATABASE_URL`; option to switch CI to a Postgres service later |
| Supabase pooler mode (transaction) breaks prepared statements / server-side cursors | Settings per skill; confirmed in ADR 0003 against Supabase's current docs |
| DCR and logout bodies undocumented | Probe the live server once during M0 (registration only, no orders); write findings to the skill |
| Live `tools/list` differs from docs or changes | Registry fails loudly; contract test diffs fixtures vs live |
| Docker Desktop not running | Compose only needed for `docker compose up`; dev can run each app directly |
| 7-day deadline | M0 scope is fixed above; anything extra goes to the backlog |

## Open questions (blocking or soon-blocking)
- **Q1 Swiggy logo:** the brand page has "PNG ↓ / SVG ↓" download buttons whose URLs I can't read. Please download the official **Swiggy square logo (SVG)** and place it at `apps/web/src/assets/brand/swiggy-square.svg`. Until then the badge shows text + a marked placeholder slot.
- **Q2 Team names/roles** for the landing page (you chose to send them).
- **Q3 `/mcp` sign-in:** please run `/mcp` and authorize the four Swiggy servers so I can record `tools/list` fixtures.
- **Q4 `.env`:** fill `DATABASE_URL`, `DIRECT_DATABASE_URL`, `DJANGO_SECRET_KEY`, `FERNET_KEYS`, `HASH_PEPPER`, `CONFIRMATION_TOKEN_SECRET` (+ a `TEST_DATABASE_URL` if you want tests on a separate Supabase DB).

## Addendum (15 Dec, after scaffold)
- Team approved the extra scaffold dependencies: `@hookform/resolvers`, `starlette` (fake-mcp), `types-jsonschema`, `globals`, `@eslint/js`, `@testing-library/*`.
- Team approved versions: Tailwind v4, react-router v8, zod v4, TypeScript pinned ~5.9, ESLint pinned ^9.
- Supabase connections verified by the team from their machine: transaction pooler :6543, session pooler :5432 (migrations and tests), all OK, Postgres 17.12, role can CREATE DATABASE.
