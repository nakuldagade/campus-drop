---
name: django-ninja-api
description: Conventions for building the Django 5 + Django Ninja async API - app structure, routers, Pydantic schemas, auth and CSRF, problem+json errors, idempotency keys, rate limits, OpenAPI and TS client generation. Use when adding or changing any backend endpoint or service.
---

# Django Ninja API conventions

## Structure per app
- `models.py`: data, constraints and indexes. Use `CheckConstraint` for state invariants and non-negative paise.
- `services/*.py`: business logic. These are pure functions or classes, take typed inputs and have no `HttpRequest`. They wrap DB writes in `transaction.atomic()` and use `select_for_update()` for state transitions.
- `schemas.py`: Ninja `Schema` classes (Pydantic v2). Use separate `In` and `Out` schemas. Money fields end in `_paise: int`.
- `api.py`: a `Router` whose handlers are thin and **async**. ORM calls use the async API (`aget`, `afilter`, `acreate`) or `sync_to_async` for complex blocks.
- `tests/`: `test_services.py`, `test_api.py`.

## API object
- `NinjaAPI(title="Campus Drop API", version="1.0.0", urls_namespace="v1", csrf=True)`, mounted at `/api/v1/`, with docs at `/api/docs` in dev only.
- Global exception handlers map domain errors to RFC 7807 problem+json: `{type, title, status, detail, correlation_id}`. Never leak stack traces or upstream payloads.
- Middleware:
  - Correlation ID: reads `X-Request-ID` or generates one, puts it in structlog contextvars, and echoes it back.
  - Security headers.
  - CORS through `django-cors-headers`, allowing only `FRONTEND_ORIGIN`, with credentials.

## Auth
- Django session auth with `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SECURE=True` in prod, and `SameSite=Lax`.
  - Cross-site deploys (web on Vercel, API elsewhere) need `SameSite=None; Secure` plus `CSRF_TRUSTED_ORIGINS`. Record this choice in an ADR.
- Email OTP:
  - A 6-digit code, hashed with a 10-minute expiry and 5 attempts.
  - Rate limits of 5 per hour per email and 20 per hour per IP.
  - Allowed domains come from `COLLEGE_EMAIL_DOMAINS`.
- Role checks use the decorators `@require_role("marshal")` and `@require_role("admin")`.

## Idempotency and concurrency
- POSTs that create resources accept an `Idempotency-Key` header. Store `(user, key) → response` for 24 h.
- State transitions use `select_for_update` plus an expected-status check. A conflict returns 409 with the current state.
- Rooms carry a `version` field. `PUT lines` requires `If-Match: <version>`.

## Rate limits (`django-ratelimit`)
- Auth endpoints as above.
- Copilot: 30 turns per user per day.
- Room line updates: 60 per minute per user.
- Place, booking and confirmation: 5 per minute per user.

## OpenAPI to TypeScript
- Every handler has `response=` schemas and `summary=`.
- After API changes, run `pnpm -C packages/api-client generate` (openapi-typescript) and commit the generated types. The frontend imports only these types.

## Settings
- `config/settings/{base,dev,prod}.py`. All config comes from env through `django-environ`.
- `prod` fails to boot when required env is missing.
- `DATABASES` comes from `DATABASE_URL`; see the `supabase-postgres` skill.
- `LOGGING` is structlog JSON, with a processor that drops keys matching `token|secret|password|authorization|code_verifier`.

## Health
- `GET /api/v1/healthz` returns 200 if the process is alive.
- `GET /api/v1/readyz` checks the DB and the fake or live MCP base (DNS and TLS only, no tool call).
