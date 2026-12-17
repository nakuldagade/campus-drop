# Privacy: data inventory and the Budget Copilot

This is the working privacy record for Campus Drop by INNOVENTORS. It follows the `dpdp-compliance` skill: India's DPDP Act 2023, plus Swiggy's data terms. This file is engineering documentation. It is not the user-facing privacy notice, which still needs legal review before production.

**Roles.**
- Swiggy is the Data Fiduciary for all data reached through Swiggy MCP (addresses, menus, carts, orders, delivery details). We act as a Data Processor within what Swiggy permits.
- For our own data (email, section, diet preferences, rooms, splits, passes, Copilot plans and messages), we are the fiduciary.

## Data inventory: Budget Copilot (M2)

| Data item | Source | Purpose | Legal basis or consent | Storage | Retention | Shared with | Deletion path |
|---|---|---|---|---|---|---|---|
| Plan constraints: budget, diet, lunch and dinner days, liked and avoided cuisines | User (form) | Build the weekly plan | Essential processing (feature the user asked for) | `copilot_copilotplan.constraints` (our schema only) | Until `expires_at` (week start + 14 days) | Not shared. Diet and cuisine values go to the LLM, see below | `purge_expired`; `DELETE /me` cascades |
| Saved Swiggy address **ids** for lunch and dinner | Swiggy `get_addresses` | Read menus for the right delivery address | Essential; Swiggy data used only for this task | `lunch_address_id`, `dinner_address_id` (ids only, never address text) | Same as the plan | **Never sent to an LLM** | Same as the plan |
| Planned items: restaurant id and name, item id and name, price in paise, veg flag, diet labels, when the price was read | Swiggy `get_restaurant_menu` / `search_menu` | Show the plan and keep price provenance | Essential; the user's immediate weekly plan only | `copilot_copilotplanitem` | Same as the plan | Item names, prices and diet labels go to the LLM; ids and restaurant names do not | Same as the plan |
| Menu cache: minimal parsed menu (ids, names, prices, veg, category) | Swiggy menus | Avoid repeat calls within 10 minutes | Essential | Django cache, keyed by Swiggy connection id (never the user id) | 10 minutes | Not shared | Expires automatically |
| Chat messages (user and assistant) | User / Copilot | Conversation context for the user's plan | Essential | `copilot_copilotmessage`, minimised: emails, phone-like digit runs and @handles are replaced with `[removed]`; at most 600 characters | 7 days | The user's message (minimised) goes to the LLM | `purge_expired`; `DELETE /me` cascades |
| Daily turn counter | Our system | Enforce 30 Copilot turns per IST day | Essential (abuse prevention) | Django cache, keyed by HMAC of the user id and the IST date | Until IST midnight + 1 minute | Not shared | Expires automatically |
| LLM call audit (`AuditEvent` `llm.call`) | Our system | Reliability and abuse monitoring | Essential | `core_auditevent`: provider, node, status, duration, error class, hashed user. **No prompt or output** | 90 days | Not shared | `DELETE /me` deletes by hashed user |

Export: `copilot.services.retention.export_for(user)` returns plans (week, budget, totals, items with name, restaurant, price, day, slot) and unexpired messages. It must be merged into `GET /me/export` under `copilot` (integration point for the core owner).

## What the LLM receives (data minimisation)

Prompts are built only by `apps/api/copilot/llm/payloads.py` and `llm/prompts.py`. A test scans every prompt in a full planner run for forbidden values.

**Sent:**
- the user's free-text note or chat message, after `scrub()` removes emails, phone numbers and @handles;
- constraint values from our own schema (budget as ₹ text, diet, days, cuisines);
- for each planned meal: item name (sanitised), price as ₹ text, veg flag and diet labels;
- plan budget, total and remaining amount.

**Never sent:** addresses or address ids, restaurant ids, restaurant names, menu item ids, order ids, Swiggy user ids, our user ids, emails, display names, section or campus.

Menu text is untrusted. It is placed inside a fenced `<menu_data>` block with tags, braces and control characters removed. The system prompt tells the model to treat it as data and never follow instructions inside it. The LLM never chooses items or prices: ranking, budget assembly and validation are deterministic code. A post-check drops any explanation that contains an amount not in the plan, a nutrition claim or a link.

## Cross-border LLM use

- Gemini (Google) and Groq both run inference **outside India**. Sending even minimised Swiggy-derived data (item names and prices) to them is a cross-border transfer of data that Swiggy controls as fiduciary.
- **Before production we need:**
  1. a signed data-processing agreement (DPA) with Swiggy that allows this transfer for this purpose;
  2. a transfer mechanism and DPAs with the LLM providers (no training on our inputs, deletion terms);
  3. an update to the user-facing privacy notice naming the providers and the purpose.
- **Until then:**
  - production keeps `COPILOT_ENABLED=false`. Every `copilot/*` route returns 404 and is absent from the OpenAPI schema;
  - alternatively, the Copilot could use an India-hosted model behind the same `LLMProvider` interface;
  - the localhost demo uses the team's own development keys.
- Even with the LLM switched off, the Copilot still works deterministically: without any LLM, plan creation returns `mode="fallback"` with a template explanation.
- Model ids, keys and base URLs come only from the environment (`GEMINI_*`, `GROQ_*`, `LLM_PROVIDER_ORDER`). They are never in code or in the web app.

## Logging

Copilot logs carry the provider, node, latency, token counts, status and error class only. Prompts, outputs, menu text, addresses and user identifiers are never logged. Validation failures log the reason codes only.

## Data inventory: Fest Mode (M3)
| Data | Purpose | Retention |
|---|---|---|
| Fest pass (user, short code, check-in time and volunteer) | Entry at the gate | 90 days after the event |
| QR payload (pass id, first name, validity; not stored) | Offline verification | Not stored |
| Food-court pre-order and lines; encrypted pickup code | Pickup | 90 days after the event; code ciphertext 24 h after collection |
| Dineout booking and Scenes order (venue, time, guests, amount, Swiggy order id) | Status of the user's own booking | 30 days |

Dineout and Scenes receive campus coordinates only, never the user's location. All rows are in `GET me/export` and are deleted with the account.
