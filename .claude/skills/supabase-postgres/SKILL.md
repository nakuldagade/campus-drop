---
name: supabase-postgres
description: How the Django backend uses Supabase as managed Postgres - connection strings (pooler vs direct), migrations, encryption of tokens at rest, retention jobs, seed data, and why the browser never talks to Supabase. Use when touching models, migrations, DB settings or data retention.
---

# Supabase Postgres via Django

## Principles
- Supabase is **only** a managed Postgres here. The browser never uses `supabase-js`, and RLS is not the security boundary: Django is. Enable RLS with no policies on all tables anyway, as defence in depth, so the anon and authenticated roles can't read anything.
- Never commit Supabase keys. The service role key is not needed at all.

## Connections
- `DATABASE_URL`: the Supabase **pooler** connection, used by the running app.
  - In **transaction** pooling mode, set `DISABLE_SERVER_SIDE_CURSORS = True` and turn off psycopg prepared statements (`"OPTIONS": {"prepare_threshold": None}`).
  - Check Supabase's current docs for exact ports and modes and record the result in an ADR.
- `DIRECT_DATABASE_URL`: the direct or session connection, used **only** for `migrate` (`manage.py migrate --database=direct` or an env switch).
- `CONN_MAX_AGE=0` on serverless hosts and 60 on container hosts.
- Local dev uses the Postgres 16 container in `infra/docker-compose.yml`, which mirrors Supabase's extensions (`pgcrypto`).

## Modelling rules
- Primary keys are UUIDs (`uuid7` if available, else `uuid4`).
- Money uses `PositiveIntegerField` in paise.
- Timestamps are `created_at` and `updated_at` (auto) and timezone-aware (`USE_TZ=True`, display in `Asia/Kolkata`).
- Status fields use `TextChoices`, with a `CheckConstraint` against valid values and an index on `(status, created_at)`.
- Swiggy tokens: `BinaryField` holding Fernet ciphertext, via `swiggy/vault.py` (`encrypt(str) -> bytes`, `decrypt(bytes) -> str`, `MultiFernet` for rotation).
- Personal identifiers (Swiggy user ID, if available) are stored only as HMAC-SHA256 with `HASH_PEPPER`.
- No JSON column stores a full Swiggy response. Keep only a `pricing_snapshot` (items, `to_pay`, fees) at placement for receipts and splits.

## Retention (management command `purge_expired`, run daily via cron or a host scheduler)
- Copilot chat messages: delete after 7 days.
- OTP codes: delete after 1 day.
- Idempotency records: delete after 24 h.
- OAuth `state`/verifier rows: delete after 1 day.
- Revoked Swiggy connections: wipe the tokens immediately.
- Audit events: keep 90 days.

## Seed data (`manage.py seed_demo`)
- Campus DJSCE, gates 1–3 (pickup at gate 1), 6 demo sections with staggered break times, 2 marshals, Trinity 2027 event (17–19 Mar), and 4 fictional food-court vendors.
- Demo users use the `@example.edu` domain in dev only.
