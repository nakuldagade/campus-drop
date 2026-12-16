# API reference (M0)

The contract is `docs/api-contract-m0.md` (authoritative for schemas and problem types). This file lists what is implemented and how to use it. The OpenAPI document (`/api/v1/openapi.json`) and the Swagger UI (`/api/v1/docs`) are served in DEBUG only; client generation runs against dev settings. `/admin/` is mounted only when `ADMIN_ENABLED` (default on in dev, off in prod). TS types are generated into `packages/api-client` (`pnpm -C packages/api-client generate`).

Base path: `/api/v1`. JSON is snake_case, IDs are UUIDs, timestamps are RFC 3339 UTC (`...Z`), money (none in M0) is integer paise.

## Conventions
- **Auth**: Django session cookie `sessionid` (HttpOnly, SameSite=Lax, Secure in prod). "auth" below means a signed-in, active user; otherwise 401 `unauthenticated`.
- **CSRF**: enforced on every POST/PATCH/DELETE under `/api/`, including anonymous ones (Ninja's own exemption is overridden by `core.middleware.ApiCsrfViewMiddleware`). Call `GET auth/csrf` first, then send `X-CSRFToken` and `credentials: "include"`. The token rotates on `auth/email/verify`; use the one in the response body.
- **Correlation**: every response has `X-Request-ID` (an incoming value matching `^[A-Za-z0-9-]{8,64}$` is echoed, otherwise a UUID4). It is the problem `correlation_id`.
- **Caching**: every `/api/` response carries `Cache-Control: no-store`.
- **Errors**: `application/problem+json` with `type` (`urn:campus-drop:problem:<slug>`), `title`, `status`, `detail`, `correlation_id`, plus `errors` (validation) and `retry_after_seconds` (429/503, also as `Retry-After`). All mapping lives in `core/errors.py`; other apps raise a `DomainError` subclass (set `slug`, `status`, `title`, `default_detail`) and it is mapped automatically. Unhandled exceptions become a generic `internal-error` with no stack trace.
- **Rate limits**: `django-ratelimit` on the Django DB cache (`django_cache` table, managed by `core.CacheEntry`). OTP start limits are counted from `core_emailotp` rows. Per-IP limits are abuse-level (200/h) because of campus NAT; the client IP honours `X-Forwarded-For` only when `TRUSTED_PROXY_COUNT` > 0 (see ADR 0002). `readyz` is limited to 30/min per IP (429 problem+json).
- **Idempotency**: a fresh `in_progress` key returns 409; one older than `IDEMPOTENCY_IN_PROGRESS_TTL_SECONDS` (120) is treated as a crashed attempt and reclaimed. Callers must still verify upstream state before repeating a side effect.
- **Idempotency**: `core.services.idempotency` (24 h, per user and key) is built and tested; no M0 endpoint needs the header.

## Endpoints implemented by `core` and `campus`
| Method and path | operationId | Auth | Success | Notes |
|---|---|---|---|---|
| `GET auth/csrf` | `auth_csrf` | anon | 200 `{csrf_token}` | sets `csrftoken` cookie, 60/min/IP |
| `POST auth/email/start` | `auth_email_start` | anon, CSRF | 202 `{status, expires_in_seconds, resend_after_seconds}` | 422 `email-domain-not-allowed`/`validation-error`; 429 `otp-cooldown`/`rate-limited`; 503 `email-unavailable` |
| `POST auth/email/verify` | `auth_email_verify` | anon, CSRF | 200 `{me, csrf_token}` | 400 `otp-invalid`; 429 `otp-attempts-exceeded`/`rate-limited`; 403 `account-disabled`; sets `sessionid` |
| `POST auth/logout` | `auth_logout` | anon or auth, CSRF | 204 | no-op when signed out; does not disconnect Swiggy |
| `GET me` | `me_get` | auth | 200 `MeOut` | 120/min/user |
| `PATCH me` | `me_update` | auth, CSRF | 200 `MeOut` | absent field unchanged; unknown fields and `essential` rejected (422); analytics consent appends a row only on change |
| `GET me/export` | `me_export` | auth | 200 JSON attachment | 5/h/user; never contains tokens |
| `DELETE me` | `me_delete` | auth, CSRF | 204 | calls `swiggy.services.revoke_for_user` if present, then cascades; 3/h/user |
| `GET campus/sections` | `campus_sections_list` | auth | 200 `{sections}` | active only, sorted by campus code then section code |
| `GET healthz` | `healthz` | anon | 200 `{status:"ok"}` | no dependencies |
| `GET readyz` | `readyz` | anon | 200 or 503 `{status, mcp_mode, checks}` | DB `SELECT 1` and DNS+TCP/TLS connect to `SWIGGY_MCP_BASE`, 2 s each, no tool call, not problem+json |

Endpoints 9 to 13 (`swiggy/connect`, `auth/swiggy/callback`, `swiggy/status`, `swiggy/disconnect`, `dev/swiggy/tools`) are implemented in `apps/api/swiggy/api.py` and mounted from `config/api.py`.

## Management commands
- `seed_demo`: DEV ONLY (refuses when `DEBUG` is False). Idempotent. Campus SVKM DJSCE, Mumbai (demo), gates 1 to 3, pickup point at gate 1, sections `DEMO-A`..`DEMO-F` ("Demo Section X", `is_demo=true`) with staggered Mon to Fri breaks, 2 marshals and 6 students on `@example.edu`.
- `purge_expired`: retention (OTP 1 day, idempotency 24 h, audit 90 days, OAuth state 1 day). Run daily.
- `enable_rls`: idempotently enables RLS (no policies) on every table. Run after adding apps whose tables post-date `core.0002_enable_rls`.

## Settings used by core
`COLLEGE_EMAIL_DOMAINS` (exact domain match; dev adds `example.edu`), `CONSENT_VERSION`, `FRONTEND_ORIGIN` (CORS and CSRF trusted origin), `EMAIL_*` and `DEFAULT_FROM_EMAIL` (Gmail SMTP in dev `.env`; tests force locmem), `HASH_PEPPER`, `LOG_LEVEL`.
