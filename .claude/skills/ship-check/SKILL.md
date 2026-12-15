---
name: ship-check
description: End-of-milestone release gate for Campus Drop - runs all checks, walks the Swiggy go-live checklist, brand and DPDP checks, and writes a pass/fail report to docs/PROGRESS.md. Use at the end of every milestone or before any deploy, or when the user types /ship-check.
---

# Ship check

Run every step in order and report a table of PASS, FAIL or N/A with evidence (command output or a screenshot path). Stop and list fixes if anything fails.

## 1. Automated
- `cd apps/api && uv run ruff check . && uv run mypy . && uv run pytest -q --cov`
- `pnpm -C apps/web lint && pnpm -C apps/web typecheck && pnpm -C apps/web test --run`
- `pnpm -C apps/web e2e` (fake mode)
- `gitleaks detect --no-banner`
- `pnpm -C apps/web build`, and confirm the bundle has none of these strings: `mcp.swiggy.com`, `GEMINI`, `GROQ`, `access_token`, `refresh_token`, `postgres://`

## 2. Swiggy go-live checklist (from Swiggy's "Ship to production" page)
- [ ] Redirect URIs match exactly (localhost for dev; HTTPS hosted URIs emailed to builders@swiggy.in).
- [ ] Error handling has explicit branches for 401/-32001, 419, 403, 429 and upstream timeouts.
- [ ] Order placement uses check-then-retry, never a blind retry. The concurrency test is green.
- [ ] No order is placed without user-visible confirmation of items and total (the confirmation-token test is green).
- [ ] Correlation ID logged on every tool call. Metrics: latency p50/p95, success rate, 4xx/5xx and refresh frequency.
- [ ] Runbook has a section per error class.
- [ ] Retention, deletion and consent flows work (export and delete tested).
- [ ] Rollout plan documented (staging 48 h green before requesting production; ramp 1% → 100%).

## 3. Product checks
- [ ] "Powered by Swiggy" is visible near results, cart, confirmation and tracking (check screenshots).
- [ ] The concept banner is visible, and there are no "official" claims.
- [ ] The ₹1,000 cap, one restaurant per cart, and tracking at 10 s or more are enforced.
- [ ] Swiggy-internal dependencies are labelled in the UI and listed in `docs/swiggy-dependencies.md`.
- [ ] Accessibility: no serious axe violations. Lighthouse mobile: performance at least 85, accessibility at least 95.

## 4. Report
Append to `docs/PROGRESS.md`: the milestone, date (IST), the results table, known issues, and the next steps.
