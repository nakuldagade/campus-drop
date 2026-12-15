---
name: testing-qa
description: Test strategy and tooling for Campus Drop - pytest/pytest-django/respx for the API, the fake MCP server and scenario headers, Vitest + RTL + MSW for the web app, Playwright end-to-end journeys with axe accessibility checks, coverage targets and CI wiring. Use when writing or fixing tests or setting up CI.
---

# Testing and QA

## Principles
- All automated tests run with `MCP_MODE=fake` against `apps/fake-mcp`. **No test ever calls live Swiggy or a live LLM.**
- Write tests first for every acceptance criterion in `BUILD_PROMPT.md` §6.
- Every bug fix starts with a failing test.

## Backend (`apps/api`)
- Tools: pytest, pytest-django, pytest-asyncio, respx (mocks the LLM HTTP), freezegun (drop windows and cut-offs), factory-boy, coverage.
- Layers:
  - Unit: services, the split maths (property tests with `hypothesis`: shares sum exactly to `to_pay`), diet heuristics, ranking, confirmation-token signing and expiry, the retry policy, and error mapping.
  - Integration: the OAuth flow against fake endpoints, the full room journey against the fake MCP, and each fake scenario (`closed_restaurant`, `min_order`, `cart_changed`, `upi_pending_then_paid`, `rate_limited`, `token_expired`, `server_error`).
  - Concurrency: two parallel `place` calls produce exactly one order (asyncio.gather plus DB locking).
  - Contract: the fake MCP's tools/list fixtures validate against the wrappers' expected schemas, and a scheduled manual job diffs them against live `tools/list`.
- Coverage target: at least 85% on `swiggy/`, `drop/` and `copilot/`.

## Frontend (`apps/web`)
- Vitest + React Testing Library + MSW. Handlers are generated from OpenAPI types.
- Test components with all states (loading, empty, error, success) and the `CapMeter` thresholds.
- Test hooks for polling intervals: tracking polls at 10 s or more, and payment status follows the server-given interval.

## End to end (Playwright, in `apps/web/e2e`)
- `drop.spec.ts`: sign in, set section, connect Swiggy (fake), create room, two members add items, hit the cap warning, cut-off locks, confirm, COD place, track, see the pickup code, marshal hands over, split shown.
- `drop-upi.spec.ts`: UPI bridge, then `upi_pending_then_paid`.
- `copilot.spec.ts`: a ₹1,200 Jain plan stays within budget; swap an item; schedule a lunch into a drop.
- `fest.spec.ts`: register a pass, see the QR, verify it in the scanner, search Dineout, confirm-gated booking.
- Every spec runs `@axe-core/playwright` on key screens and fails on serious or critical violations.
- Viewports: iPhone 13 (390×844) and Desktop Chrome 1280×800.

## CI (`.github/workflows/ci.yml`)
- Jobs: `lint` (ruff, eslint), `typecheck` (mypy, tsc), `test-api` (Postgres service), `test-web`, `e2e` (docker compose up api + web + fake-mcp, then Playwright), `build`, and `gitleaks`.
- Cache uv and pnpm. Upload the Playwright report as an artifact on failure.
