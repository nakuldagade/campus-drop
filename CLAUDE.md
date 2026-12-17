# Campus Drop by INNOVENTORS: project memory for Claude Code

The app is named "Campus Drop by INNOVENTORS"; "Swiggy Campus" is only the pitch-deck concept name. Sign-in is limited to `@svkmmumbai.onmicrosoft.com` emails. This is a student product on Swiggy MCP (Food, Instamart, Dineout, Scenes) for Team INNOVENTORS, SVKM DJSCE, Mumbai. The full spec is in `BUILD_PROMPT.md`. This file holds the rules that apply to every task.

New here: `CONTRIBUTING.md` has setup and known traps; `docs/PROGRESS.md` has the current state.

## Golden rules
1. **The backend owns every external call**: Swiggy MCP, LLMs, email, and the database. The frontend calls only `/api/v1/*`. No secrets, tokens or `mcp.swiggy.com` URLs anywhere under `apps/web`.
2. **Never place an order, booking or ticket without a valid signed confirmation token** that matches the items and total the user saw.
3. **Never blindly retry order placement.** Wait 2–5 s, call `get_food_orders`, and retry only if the order definitely does not exist.
4. **Enforce Swiggy limits:** ₹1,000 cart cap, one restaurant per cart, no scheduled delivery, COD or UPI only (never ask for a UPI ID), tracking polled no faster than every 10 s.
5. **Money is integer paise.** Display it as ₹ with Indian grouping.
6. **DPDP:** keep logs payload-free (correlation ID, tool, hashed user, duration, status). Swiggy data is used only for the user's immediate task. Analytics needs opt-in. The LLM gets item names, prices and diet flags only.
7. **Brand:** show "Powered by Swiggy" with the square logo near results, cart, confirmation and tracking. Show the persistent concept label. Make no "official" claims, and use no proprietary Swiggy fonts or illustrations.
8. **Do not fake Swiggy-internal capabilities.** Label them and log them in `docs/swiggy-dependencies.md`.
9. **`MCP_MODE=fake` for all automated tests and CI.** Live order tools are human-only.

## Stack
- Web: React 19, TypeScript strict, Vite, Tailwind + shadcn/ui, TanStack Query, Zustand, RHF + Zod, Framer Motion.
- API: Django 5 + Django Ninja (async), `mcp` SDK, LangGraph, structlog.
- Database: Supabase Postgres through the Django ORM. Run migrations on the direct or session connection; run the app on the pooler.
- LLM: Gemini, then Groq, behind a `LLMProvider` interface. Model IDs come from env.

## Commands (keep these current)
- Install: `uv sync` (in `apps/api`), `pnpm i` (root)
- Run everything: `docker compose -f infra/docker-compose.yml up`
- API dev: `cd apps/api && uv run python manage.py runserver 8000`
- Web dev: `pnpm -C apps/web dev` (port 5173)
- Fake MCP: `cd apps/fake-mcp && uv run python server.py` (port 8765)
- Tests: `cd apps/api && uv run pytest -q`, `pnpm -C apps/web test --run`, `pnpm -C apps/web e2e`
- Types: `cd apps/api && uv run mypy .`, `pnpm -C apps/web typecheck`
- Lint and format: `uv run ruff check --fix . && uv run ruff format .`, `pnpm -C apps/web lint --fix`
- Regenerate the TS client: `pnpm -C packages/api-client generate` (reads `http://localhost:8000/api/v1/openapi.json`)

## Conventions
- Python:
  - Services in `<app>/services/*.py` with no HTTP code.
  - Ninja routers in `<app>/api.py`; schemas in `<app>/schemas.py`.
  - Domain errors are mapped to problem+json in one place.
- TS:
  - Feature folders under `src/features/*`.
  - Server state in TanStack Query only; Zustand for UI-only state.
  - All API types come from `packages/api-client`.
- Tests live next to the code they cover. Each feature has one Playwright spec per journey.
- Conventional commits on feature branches. No direct commits to `main`.
- Update `docs/PROGRESS.md` at the end of every task. Record decisions in `docs/adr/`.

## Skills to load
- `swiggy-mcp-integration`: anything touching Swiggy
- `swiggy-brand-ui`: any UI work
- `django-ninja-api`: endpoints
- `supabase-postgres`: models and DB config
- `copilot-llm`: C2
- `dpdp-compliance`: data, logs and consent
- `testing-qa`: tests
- `ship-check`: end of each milestone
- `new-mcp-tool`: wrapping a new Swiggy tool
