# M2 API contract and data model: C2 Budget Copilot

- Status: agreed contract for M2 (2026-12-16). Extends `docs/api-contract-m0.md` and `docs/api-contract-m1.md`; all conventions carry over.
- ADR: 0019 (graph, LLM router over httpx, price provenance).
- Skill: `copilot-llm`.

## 1. Conventions added in M2
- **Feature flag:** `COPILOT_ENABLED` (default `true` in dev and test, `false` in prod until a DPA exists, per `dpdp-compliance` rule 9). When false, every `copilot/*` route returns 404 `not-found` and is absent from the OpenAPI.
- **Turn budget:** `COPILOT_DAILY_TURNS=30` per user per IST day.
  - `POST copilot/plan`, `POST copilot/chat` and swap each count one turn, whether or not the LLM was used.
  - The counter lives in `core.ratelimit` with group `copilot-turns` and rate `30/d`.
  - Every Copilot response includes `turns_left_today`.
- **Budget units:**
  - `budget_paise` is an integer, 10000–2000000 (₹100–₹20,000).
  - The UI enters rupees and sends paise.
- **Plan totals are item prices only**, as returned by Swiggy tools. The UI always shows "Item prices from Swiggy menus. Delivery fees and taxes are added at checkout."
  - Assembly targets ≤ `COPILOT_HEADROOM_BP` (default 8500 = 85%) of the budget to leave room for fees.
  - Validation guarantees ≤ 100%.
- **Never auto-order.** No Copilot endpoint calls a placement, cart or coupon tool. Schedule-lunch creates or joins a room only.

## 2. Problem types added in M2

| Slug | Status | When | Extra fields |
|---|---|---|---|
| `copilot-turn-limit` | 429 | 30 turns used today | `retry_after_seconds` (to IST midnight) |
| `copilot-unavailable` | 503 | All LLM providers failed **and** the request needs the LLM (free-text chat). Plan creation never raises this; it degrades to `mode="fallback"` | `fallback`: `"use_form"` |
| `budget-infeasible` | 422 | The cheapest valid item per requested slot exceeds the budget | `min_budget_paise`, `slots` |
| `no-candidates` | 422 | No OPEN restaurant or orderable item matched the diet for a slot | `slots` |
| `plan-not-found` | 404 | Unknown plan, or another user's plan | |
| `swap-no-alternative` | 409 | No alternative keeps the plan within budget and diet | |
| `schedule-not-allowed` | 409 | Not a lunch item, the day has no break for my section, or the drop is past cut-off | `reason` |

M1 types reused by schedule-lunch: `profile-incomplete`, `drop-not-open`, `already-hosting-in-drop`, `cart-replace-ack-required`, `room-state-conflict`, `menu-item-unavailable`, `cart-cap-exceeded` and swiggy-*.

## 3. Shared schemas
```ts
type Slot = "lunch" | "dinner";
type DietLabel = "veg" | "likely_jain" | "protein_rich";

interface PlanItemOut {
  id: UUID; day: 0|1|2|3|4|5|6 /* 0 = Monday */; date: string; slot: Slot;
  restaurant: { id: string; name: string };
  menu_item_id: string; name: string; price_paise: number; is_veg: boolean | null;
  diet_labels: DietLabel[];              // "likely_jain" shown as "Likely Jain-friendly · confirm with restaurant",
                                         // "protein_rich" as "Protein-rich (estimate)"
  price_fetched_at: DateTime;            // when the tool returned it
  scheduled_room_code: string | null;    // lunch only, after schedule-lunch
  can_schedule: boolean;                 // lunch && my section has a break that day && drop open
}

interface PlanOut {
  id: UUID; week_start: string /* Monday, YYYY-MM-DD */; status: "active" | "archived";
  mode: "ai" | "fallback";               // fallback = no LLM used (both providers failed)
  budget_paise: number; total_paise: number; remaining_paise: number;   // total <= budget always
  constraints: { diet: DietPreference[]; lunch_days: number[]; dinner_days: number[];
                 cuisines_like: string[]; cuisines_avoid: string[] };
  days: { day: number; date: string; slots: { slot: Slot; item: PlanItemOut | null }[] }[];
  explanation: string; explanation_source: "llm" | "template";
  spend: { planned_paise: number;        // = total_paise
           ordered_paise: number };      // Σ my SplitEntry.amount_due_paise in drop orders PLACED..HANDED_OVER this week (our data)
  notes: { price: string; diet: string }; // fixed copy (section 1 and skill)
  generated_at: DateTime; turns_left_today: number; powered_by_swiggy: true;
}
```

## 4. Endpoints

| # | Method and path | operationId | Auth | Idempotency | Rate limit |
|---|---|---|---|---|---|
| 1 | `POST copilot/plan` | `copilot_plan_create` | auth+swiggy | optional | turn budget + 6/min/user |
| 2 | `POST copilot/chat` | `copilot_chat` | auth+swiggy | | turn budget + 10/min/user |
| 3 | `GET copilot/plans/current` | `copilot_plan_current` | auth | | 60/min/user |
| 4 | `POST copilot/plans/{id}/items/{itemId}/swap` | `copilot_plan_swap` | auth+swiggy, owner | | turn budget + 10/min/user |
| 5 | `POST copilot/plans/{id}/schedule-lunch` | `copilot_plan_schedule_lunch` | auth+swiggy, owner | required | 10/min/user |

### 1. `POST copilot/plan`
- In:
  ```ts
  { budget_paise: number;                       // 10000..2000000
    diet: DietPreference[];                     // same rules as profile (default: profile's)
    lunch_days: number[];                       // subset of 0..4, default [0,1,2,3,4]; [] = no lunches
    dinner_days: number[];                      // subset of 0..6, default []; needs dinner_address_id if non-empty
    lunch_address_id?: string;                  // saved Swiggy address at campus (required if lunch_days non-empty)
    dinner_address_id?: string;                 // saved PG address
    cuisines_like?: string[];                   // ≤ 5 items, each ^[A-Za-z ]{2,30}$
    cuisines_avoid?: string[];                  // ≤ 5
    notes?: string;                             // ≤ 300 chars, free text, parsed by LLM into the fields above
    week_start?: string }                       // a Monday; default = this Monday if today ≤ Wed else next Monday
  ```
- 201: `PlanOut`. It archives any previous active plan.
- Behaviour (ADR 0019):
  1. `parse_constraints`: the LLM runs **only** if `notes` is present. Its JSON output may only narrow or extend fields with allowed values, and the form fields win on conflict. If the LLM fails, `notes` is ignored and the run continues.
  2. `retrieve`.
  3. `rank`.
  4. `assemble`.
  5. `explain`: the LLM writes the explanation, or a template is used on failure.
  6. `validate`.
  7. Persist.
- Errors: 401, 409 swiggy-*, 422 `validation-error` / `budget-infeasible` / `no-candidates` / `address-not-found`, 429 `copilot-turn-limit` / `rate-limited`.

### 2. `POST copilot/chat`
- In: `{ message: string /* 1..500 */; plan_id?: UUID }`.
- 200:
  ```ts
  { reply: string;                    // LLM text, post-checked (no ₹ amount not in the plan)
    action: "replanned" | "swapped" | "budget_changed" | "explained" | "clarify" | "none";
    plan: PlanOut | null; turns_left_today: number }
  ```
- Behaviour: the LLM maps the message to one **intent** from a JSON schema:
  - `{intent: "replan", changes: {...allowed constraint fields}}`
  - `{intent: "swap", item_ref: {day, slot}, preference}`
  - `{intent: "set_budget", budget_paise}`
  - `{intent: "explain"}`
  - `{intent: "clarify", question}`
  - `{intent: "none"}`

  Code then executes the intent with the same deterministic services as #1 and #4. The LLM never produces items or prices.
- The message is stored minimised (section 5) and expires in 7 days.
- Errors: 404 `plan-not-found`, 429, 503 `copilot-unavailable` (with `fallback:"use_form"`), plus the errors of the executed action.

### 3. `GET copilot/plans/current`
- 200: `{ plan: PlanOut | null }`. This is the active plan whose week includes today or is upcoming.
- `spend.ordered_paise` is recomputed on each call from our own `SplitEntry` data.
- No Swiggy calls.

### 4. `POST copilot/plans/{id}/items/{itemId}/swap`
- In: `{ preference?: "cheaper" | "different_restaurant" | "any" }` (default `"any"`).
- 200: `PlanOut`.
- Behaviour:
  1. Re-retrieve candidates for that slot. The menu cache is 10 min, so a cache miss re-calls the tools.
  2. Exclude the current item and repeats on the same day.
  3. Rank and pick the best that keeps `total ≤ budget`.
  4. **Re-price every other item in the plan whose `price_fetched_at` is older than 10 min** from the fresh tool data. If any item vanished or rose in price so that the plan would go over budget, the swap response also replaces those items (validated as a whole).
  5. Validate.
- The explanation is regenerated only if the LLM is available; otherwise it is kept.
- Errors: 404, 409 `swap-no-alternative`, 429.

### 5. `POST copilot/plans/{id}/schedule-lunch`
- Headers: `Idempotency-Key` (required).
- In:
  ```ts
  { item_id: UUID;                            // a lunch PlanItem
    mode?: "auto" | "join" | "create";        // default auto
    room_code?: string;                       // required for join
    replace_swiggy_cart_ack?: true }          // required when a room is created
  ```
- 201: `{ room_code: string; created: boolean; drop: DropSummary; item: PlanItemOut }`.
- Behaviour:
  1. Date = plan `week_start + day`. The user's section must have a break that weekday. `ensure_windows(campus, date)` runs, and the drop must be in phase `open`.
  2. `auto`: if exactly one DRAFT room in that drop has the same `restaurant_id` and is joinable, join it. Otherwise create a room, as host, using the plan's `lunch_address_id`. This needs the acknowledgement, or 422 `cart-replace-ack-required` is returned so the UI can ask and resend.
  3. Add the item (quantity 1) to my lines through the M1 `rooms` service. This applies the menu-cache price, orderability, the cap and the version bump.
  4. Set `scheduled_room`.
- It **never** syncs, confirms or places. The copy reads "Added to your Monday drop room. You'll confirm and pay at cut-off."
- Errors: 404, 409 `schedule-not-allowed` / `drop-not-open` / `already-hosting-in-drop` / `room-state-conflict` / `cart-cap-exceeded`, 422, 428, 429.

## 5. Data model (copilot app)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **CopilotPlan** | `id`; `user` FK CASCADE; `week_start` Date; `status` `active`/`archived`; `mode` `ai`/`fallback`; `budget_paise` PositiveInt; `total_paise` PositiveInt; `constraints` JSONB (our validated constraint schema only; no Swiggy data); `lunch_address_id` Char(64) blank; `dinner_address_id` Char(64) blank; `explanation` Text (≤ 1200); `explanation_source` `llm`/`template`; `generated_at`; `expires_at` (`week_start + 14 d`); `created_at`; `updated_at` | Check `total_paise <= budget_paise` (**DB guarantee of the budget AC**); Check `budget_paise BETWEEN 10000 AND 2000000`; Check `extract(isodow from week_start) = 1` (Monday); Check status, mode and source in choices; Partial unique `(user)` WHERE `status='active'`; Index `(user, -created_at)`, `(expires_at)`, `(status, created_at)` |
| **CopilotPlanItem** | `id`; `plan` FK CASCADE; `day` PositiveSmallInt; `slot` `lunch`/`dinner`; `restaurant_id` Char(64); `restaurant_name` Char(200); `menu_item_id` Char(64); `name` Char(200); `price_paise` PositiveInt; `is_veg` bool null; `diet_labels` ArrayField(Char(16)); `source_tool` `get_restaurant_menu`/`search_menu`; `price_fetched_at`; `scheduled_room` FK drop.GroupRoom null SET_NULL; `created_at`; `updated_at` | Unique `(plan, day, slot)`; Check `day BETWEEN 0 AND 6`; Check `price_paise BETWEEN 1 AND 100000`; Check `slot <> 'lunch' OR day <= 4`; Check `diet_labels <@ ARRAY['veg','likely_jain','protein_rich']` |
| **CopilotMessage** | `id`; `user` FK CASCADE; `plan` FK null SET_NULL; `role` `user`/`assistant`; `content` Text (≤ 600, minimised: emails, phone-like digit runs ≥ 7, and `@handles` replaced with `[removed]`); `intent` Char(16) blank; `created_at`; `expires_at` (`created_at + 7 d`) | Check role in choices; Index `(user, created_at)`, `(expires_at)` |

Invariant maintained by the service and tested: `plan.total_paise == Σ items.price_paise`.

LLM calls are audited as `AuditEvent(event="llm.call", server=<provider>, tool=<node>, status, duration_ms, error_class)`. Token counts go to structlog only. Prompts and outputs are never logged.

Retention (`purge_expired`):
- `CopilotMessage`: 7 days.
- `CopilotPlan` and items: at `expires_at`.
- These Swiggy-derived item names and prices serve the user's weekly plan only.

`me/export` adds plans (week, budget, totals, items: name, restaurant, price, day, slot) and unexpired messages. `DELETE me` cascades.

## 6. Settings and env (M2)
- `COPILOT_ENABLED`
- `COPILOT_DAILY_TURNS=30`
- `COPILOT_HEADROOM_BP=8500`
- `COPILOT_SEED_QUERIES="thali,meals,biryani,dosa,wrap,paneer"`
- `COPILOT_MAX_RESTAURANTS=6`
- `COPILOT_MENU_PAGES=2`
- `COPILOT_RETRIEVE_BUDGET_SECONDS=20`
- `COPILOT_MIN_ITEM_PAISE=4000`
- `LLM_PROVIDER_ORDER=gemini,groq`
- `LLM_TIMEOUT_SECONDS=10`
- `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL` (default `https://generativelanguage.googleapis.com`)
- `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL` (default `https://api.groq.com/openai/v1`)
- A missing key disables that provider. Both missing means always `mode="fallback"`.

## 7. Non-negotiables check (M2)

| Rule | How M2 satisfies it |
|---|---|
| Backend-only external calls | LLM calls use httpx in `copilot/llm/`, and Swiggy calls go through `swiggy/tools/food.py`. No keys in web |
| Confirmation and no blind retry | The Copilot never calls placement, cart or coupon tools. Schedule-lunch only creates or joins rooms; placement stays in the M1 confirm flow |
| Swiggy limits | Schedule-lunch goes through the M1 rooms service (cap, one restaurant per room, no scheduling: rooms are placed at cut-off by the host) |
| DPDP | The LLM receives only constraint text, item names, prices and diet labels (allowlisted serialiser, tested). No addresses, order ids, user ids, emails or names. Messages are minimised and expire in 7 days. Plans expire. `COPILOT_ENABLED=false` in prod until a DPA exists. The cross-border note goes in `docs/privacy.md` |
| Price provenance | Every displayed price comes from a tool response captured in this run or the 10 min cache. `validate` enforces it, and the LLM text post-check removes any unknown ₹ amount (ADR 0019) |
| Brand | Plan items carry `powered_by_swiggy`, and the badge sits next to the plan list and swap results |
