# M2 C2 Budget Copilot: plan

- Status: ready to build after M1 (16 Dec 2026). No review stop (kickoff). Stop for any new dependency. The Copilot never places orders.
- Branch: `feat/m2-copilot`.
- Contract: `docs/api-contract-m2.md`.
- ADR: 0019.
- Skill: `copilot-llm`.

## Scope
**In scope:**
- LLM providers (Gemini and Groq over httpx) and the router with fallback.
- LangGraph planner: parse → retrieve → rank → assemble → explain → validate → present.
- Diet heuristics.
- Plan UI: form plus chat.
- Swap.
- Weekly spend against budget.
- Schedule a weekday lunch into my section's drop room (create or join; no placement).
- 20-case eval set with recorded LLM responses in CI.
- 30 turns per user per day.
- Feature flag.

**Out of scope:**
- Any Copilot-initiated cart sync, coupon or placement.
- Nutrition facts.
- Instamart.
- Live-LLM evals in CI (manual only).
- Multi-week history.

## Acceptance checklist (BUILD_PROMPT §6.3; each maps to a test)
- [ ] **A plan's total is always ≤ budget:**
  - assembly guarantees it;
  - `validate` re-checks it;
  - the DB check `total_paise <= budget_paise`;
  - a hypothesis test over random candidate pools and budgets (pytest).
- [ ] **No price appears that was not returned by a tool:**
  - provenance-ledger check in `validate`;
  - explanation post-check strips unknown ₹ amounts;
  - an eval metric with a 100% hard gate;
  - a Playwright check that every rendered plan price equals an API value.
- [ ] **Degrades gracefully when both providers fail:**
  - plan creation returns `mode="fallback"` with the template explanation;
  - chat returns 503 `copilot-unavailable` with `fallback:"use_form"`;
  - the UI shows the form-only path (respx both 429, then pytest and Playwright).
- [ ] Gemini runs first and Groq takes over on 429, 5xx, timeout or bad output after one repair. Model IDs come from env. No SDKs (respx tests).
- [ ] 30 turns per day: the 31st returns 429 `copilot-turn-limit` with retry-after to IST midnight (pytest).
- [ ] Menus are cached for 10 min, sharing the M1 cache. A second plan within 10 min makes no menu tool calls (pytest, counting fake calls).
- [ ] The LLM receives only names, prices and diet labels. A prompt-scan test finds no address, restaurant, order or user ids, emails or names. Menu text is fenced as data, and the injection eval case passes (pytest).
- [ ] Diet:
  - veg comes from the menu flag;
  - Jain excludes keywords and is labelled "Likely Jain-friendly · confirm with restaurant";
  - protein is labelled "Protein-rich (estimate)";
  - no calories or grams anywhere, checked by the explanation post-check (pytest + Vitest copy).
- [ ] Swap re-prices through tools, keeps total ≤ budget, and returns 409 when there is no alternative (pytest).
- [ ] "Add Monday lunch to my drop" creates or joins a room through the M1 rooms service (cap, menu price, acknowledgement), never syncs or places, and is idempotent by key (pytest + Playwright).
- [ ] Weekly spend: `ordered_paise` = my split amounts on placed drop orders this week (pytest).
- [ ] 20 eval cases in `apps/api/copilot/evals/cases.yaml` pass in CI (fake MCP plus recorded LLM). Within budget 100%, sourced 100%, diet precision ≥ 0.9.
- [ ] Playwright `copilot.spec.ts`: a ₹1,200 Jain plan stays within budget; swap an item; schedule a lunch into a drop; axe clean.
- [ ] Coverage ≥ 85% on `copilot/`. mypy strict and tsc are clean. The TS client is regenerated.

## File tree (new or changed)
```
apps/api/copilot/                      NEW app
  apps.py, models.py (CopilotPlan, CopilotPlanItem, CopilotMessage), migrations/0001_initial.py (+RLS), admin.py
  schemas.py, api.py                   5 endpoints; router mounted only if COPILOT_ENABLED
  llm/base.py, gemini.py, groq.py, router.py, payloads.py (minimised serialisers), prompts.py
  graph.py                             LangGraph StateGraph
  services/retrieve.py                 uses swiggy/tools/food.py + drop/services/menu_cache.py
  services/rank.py, assemble.py, validate.py, diet.py, explain_check.py, template.py
  services/plans.py                    create/swap/current/spend, archive previous
  services/schedule.py                 uses drop/services/rooms.py (create/join/add line)
  services/chat.py                     intent schema → deterministic actions; message minimisation
  evals/cases.yaml, evals/recordings/<case>/*.json, evals/run_evals.py, evals/test_evals.py
  tests/ test_router.py test_payloads_minimisation.py test_rank_assemble_props.py test_validate.py
         test_explain_check.py test_diet.py test_api_plan.py test_schedule.py test_turn_limit.py
apps/api/config/settings/base.py       M2 env (contract §6); INSTALLED_APPS += copilot
apps/api/config/api.py                 conditional mount
apps/api/core/management/commands/purge_expired.py   + messages 7 d, plans at expires_at
apps/api/core/services/account.py      export hooks for plans and messages
apps/fake-mcp/fake_mcp/food/data.py    richer menus (≥ 4 restaurants per seed query, Jain/protein items, ₹40–₹400)
apps/web/src/features/copilot/
  api.ts, CopilotPage.tsx, PlanForm.tsx (RHF + Zod; ₹ input → paise), AddressSelect.tsx (reuses drop AddressPicker)
  PlanWeek.tsx, PlanItemCard.tsx (diet chips "likely"/"estimate"), SpendMeter.tsx, SwapButton.tsx
  ScheduleLunchDialog.tsx (cart-replace ack when creating), ChatPanel.tsx, FallbackNotice.tsx, TurnsLeft.tsx
  e2e: apps/web/e2e/copilot.spec.ts
docs/privacy.md (cross-border LLM section), docs/runbook.md (LLM provider outage), PROGRESS, CHANGELOG
```

## Order of work (parallel lanes)
| Lane | Owner | Tasks, in order |
|---|---|---|
| **A. Swiggy integration** | `mcp-integration-engineer` | A1. Enrich the fake food fixtures (seed queries, Jain and protein items, price spread, 2 addresses: campus and PG). A2. Confirm wrapper reuse (`search_restaurants`, `get_restaurant_menu`, `search_menu`); add `vegFilter`. A3. A fake call counter exposed to tests (`/_fake/stats`). |
| **B. Copilot AI** | `copilot-ai-engineer` | B1. `llm/` providers and router with respx tests. B2. `payloads.py` and the minimisation test. B3. `diet.py`, `rank.py`, `assemble.py` with hypothesis properties. B4. `retrieve.py` with ledger and cache. B5. `graph.py`. B6. `explain_check.py` and template. B7. `validate.py`. B8. `chat.py` intent schema. B9. Evals (cases, recordings, runner) and the CI job step. |
| **C. Backend** | `backend-engineer` | C1. Models and migrations (DB check constraints). C2. Endpoints, turn limit, feature flag, problem types. C3. `schedule.py` on M1 rooms service. C4. Spend query. C5. Purge, export and delete. C6. OpenAPI and client generation. |
| **D. Frontend** | `frontend-engineer` | D1. Form (budget in ₹ → paise; diet; days; addresses; cuisines; notes) with staged loading. D2. PlanWeek, items, diet chips with disclaimers, spend meter, Powered by Swiggy next to the plan. D3. Swap. D4. Schedule dialog. D5. Chat panel plus fallback notice and turns-left. D6. All async states. |
| **E. QA** | `qa-engineer` | E1. Write acceptance tests first: budget property, provenance gate, degrade, turn limit. E2. Eval CI wiring. E3. Vitest (budget input conversion, diet copy, no client price arithmetic). E4. Playwright `copilot.spec.ts` plus axe. |
| **F. Close** | reviewers, then `ship-check` | Security and privacy: prompt payloads, message minimisation, feature flag, keys only in env. Design: disclaimers, badge. |

Lane B can start on day 4 morning in parallel with C and D (contract frozen). Lane A1 is a prerequisite for B4 and E2, so do it first (≈ 1 h).

## Risks
| Risk | Mitigation |
|---|---|
| Retrieval latency (many MCP transports) | Parallel calls (semaphore 4), 20 s budget, shared 10 min cache, staged UI. Cap restaurants at 6 and pages at 2 |
| Free-tier LLM 429s during the demo | Router fallback. The plan never depends on the LLM; the template explanation is acceptable |
| LLM invents numbers or nutrition claims | Post-check drops the explanation and uses the template. The eval metric tracks it |
| Prompt injection via menu text | Fenced data block, intents limited by JSON schema, the LLM never chooses items or prices, injection eval case |
| Provider REST shapes drift | Base URLs and models from env. Confirm shapes against current docs at implementation; recordings pin them for CI |
| Cross-border LLM (DPDP) | `COPILOT_ENABLED=false` in prod until a DPA exists. Minimal fields. `docs/privacy.md` note |
| Live menu prices change between plan and schedule | Schedule-lunch re-reads through the M1 menu cache. Placement still binds Swiggy's cart figures |

## Open questions
None blocking. Defaults:
1. **Budget counts item prices only** (fees are unknown before a cart exists). Default: 85% headroom target plus a clear note (non-blocking).
2. **Default `week_start`**: this Monday if today is Monday to Wednesday, else next Monday (non-blocking).
3. **LLM keys** are added to `.env` by the team (kickoff). Without them, dev runs in fallback mode. CI uses recordings only (non-blocking).
4. **Dinner area:** the PG address must be a saved Swiggy address. The Copilot does not geocode free-text areas, because that would send an address to the LLM (non-blocking; this is the documented default).
