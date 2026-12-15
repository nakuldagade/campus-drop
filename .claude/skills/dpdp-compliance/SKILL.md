---
name: dpdp-compliance
description: India DPDP Act and Swiggy data-and-compliance rules for this app - data inventory, purpose limitation, consent, minimisation, logging without payloads, hashing, retention, export and deletion, and cross-border LLM notes. Use when designing models, logs, analytics, Copilot prompts, or any feature that stores or sends user data.
---

# DPDP and Swiggy data rules

## Roles
- Swiggy is the **Data Fiduciary** for all data accessed through MCP. We are a **Data Processor**, limited to what Swiggy permits.
- For our own data (email, section, diet preferences, rooms, splits, passes), we are the fiduciary, and our privacy notice must say so.

## Rules
1. **Purpose limitation:** Swiggy-originated data (addresses, menus, carts, orders, delivery info) is used only for the user's immediate task. No analytics, model training or ad targeting on it without separate explicit consent.
2. **Minimisation:**
   - Store IDs and the minimal snapshots needed (pricing at placement for receipts and splits), never full tool responses.
   - Copilot prompts carry only item names, prices and diet tags.
3. **Treat all MCP inputs and outputs as personal data.** Addresses and orders count even without names.
4. **Logging:**
   - Log only `correlation_id`, tool, `hashed_user`, `duration_ms`, status and error class.
   - A structlog processor drops sensitive keys.
   - Never log tokens, OTPs, emails in clear, addresses or cart contents.
5. **Hashing:** user identifiers in logs and analytics use `HMAC-SHA256(HASH_PEPPER, id)`.
6. **Consent:**
   - Essential processing (deliver the feature) is on by default.
   - Analytics is opt-in, defaults to off, and can be changed in Profile.
   - Record each consent with its timestamp and version.
7. **Retention:** follow the `purge_expired` schedule in the `supabase-postgres` skill.
8. **User rights:**
   - `GET /me/export` returns a JSON of our data about the user.
   - `DELETE /me` hard-deletes the account and all derived data, revokes the Swiggy connection (`POST /auth/logout`) and wipes the tokens.
   - Requests about Swiggy-held data are pointed to the Swiggy app.
9. **Cross-border:**
   - LLM inference outside India (Gemini, Groq) requires a signed DPA with Swiggy before production, plus a transfer mechanism.
   - Until then, production keeps the Copilot behind a feature flag (`COPILOT_ENABLED`) or uses an India-hosted model.
10. **Breach readiness:** `docs/runbook.md` has a "suspected data exposure" section covering token revocation, key rotation and notification steps.

## Deliverable: `docs/privacy.md`
A table with columns data item, source, purpose, legal basis/consent, storage, retention, shared with, deletion path. Add a section on cross-border LLM use.
