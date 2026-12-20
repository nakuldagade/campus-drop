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
| `GET readyz` | `readyz` | anon | 200 or 503 `{status, mcp_mode, checks, copilot}` | DB `SELECT 1` and DNS+TCP/TLS connect to `SWIGGY_MCP_BASE`, 2 s each, no tool call, not problem+json. `copilot` is `{status, providers[]}` with status `ok`, `degraded`, `unconfigured`, `unknown` or `disabled`, and per provider the last outcome this process saw (`status`, a fixed `reason` code such as `http_404` or `timeout`, `at`). It makes no LLM call and never changes the 200/503 decision, because Copilot falls back to templates. Held in memory per worker, cleared on restart. |
| `GET dev/swiggy/calls?since=N` | `dev_swiggy_calls` | auth | 200 `{mode, calls, last_seq}` | DEBUG only (404 otherwise, not mounted in production). The signed-in user's recent Swiggy MCP calls newer than `since`: seq, time, server, tool, ok or error, duration, tries, error class. In memory (last 200, lost on restart), no arguments or results. 120 per minute per user |

Endpoints 9 to 13 (`swiggy/connect`, `auth/swiggy/callback`, `swiggy/status`, `swiggy/disconnect`, `dev/swiggy/tools`) are implemented in `apps/api/swiggy/api.py` and mounted from `config/api.py`.

## Management commands
- `seed_demo`: DEV ONLY (refuses when `DEBUG` is False). Idempotent. Campus SVKM DJSCE, Mumbai (demo), gates 1 to 3, pickup point at gate 1, sections `DEMO-A`..`DEMO-F` ("Demo Section X", `is_demo=true`) with staggered Mon to Fri breaks, 2 marshals and 6 students on `@example.edu`.
- `purge_expired`: retention (OTP 1 day, idempotency 24 h, audit 90 days, OAuth state 1 day). Run daily.
- `enable_rls`: idempotently enables RLS (no policies) on every table. Run after adding apps whose tables post-date `core.0002_enable_rls`.

## Settings used by core
`COLLEGE_EMAIL_DOMAINS` (exact domain match; dev adds `example.edu`), `CONSENT_VERSION`, `FRONTEND_ORIGIN` (CORS and CSRF trusted origin), `EMAIL_*` and `DEFAULT_FROM_EMAIL` (Gmail SMTP in dev `.env`; tests force locmem), `HASH_PEPPER`, `LOG_LEVEL`.

# M1: Campus Drop

The contract is `docs/api-contract-m1.md`, including section 8 (deviations from the live samples). All endpoints need a session; unsafe methods need CSRF. Money is integer paise.

`Idempotency-Key` is required on `POST rooms` and `POST rooms/{code}/place` (428 without it) and optional on join. The confirmation endpoint never stores a replay, so a token is never written to the database. `PUT rooms/{code}/lines` requires `If-Match` (428 missing, 412 stale). `GET rooms/{code}/state?since=` returns 204 when unchanged, with `X-Room-Version` on both 200 and 204.

| Method and path | operationId | Who | Limit per user | Calls Swiggy |
|---|---|---|---|---|
| `GET campus/today` | `campus_today` | any | | no |
| `GET drops/{drop_id}` | `drop_get` | any | | no |
| `GET swiggy/addresses` | `swiggy_addresses` | connected | 20/min | yes |
| `GET restaurants` | `restaurants_search` | connected | 30/min | yes |
| `GET restaurants/{id}/menu` | `restaurant_menu` | connected | 60/min | cached 10 min |
| `GET menu/search` | `menu_search` | connected | 30/min | cached |
| `POST rooms` | `room_create` | connected | 10/h | yes |
| `GET rooms/mine` | `rooms_mine` | any | 60/min | no |
| `GET rooms/{code}` | `room_get` | any | 60/min | no |
| `POST rooms/{code}/join` | `room_join` | any | 30/h | no |
| `GET rooms/{code}/menu` | `room_menu` | member | 60/min | host connection, cached |
| `PUT rooms/{code}/lines` | `room_lines_put` | member (host after lock) | 60/min | host menu, cached |
| `GET rooms/{code}/state` | `room_state` | member | 90/min | never |
| `POST rooms/{code}/lock` | `room_lock` | host | 10/min | no |
| `POST rooms/{code}/sync` | `room_sync` | host | 6/min | yes |
| `GET rooms/{code}/coupons` | `room_coupons` | host | 10/min | yes |
| `POST rooms/{code}/coupon` | `room_coupon_apply` | host | 10/min | yes |
| `GET rooms/{code}/payment-options` | `room_payment_options` | host | 10/min | yes |
| `POST rooms/{code}/confirmation` | `room_confirmation` | host | 5/min | yes |
| `POST rooms/{code}/place` | `room_place` | host | 5/min | yes, placement safety (ADR 0012) |
| `POST rooms/{code}/cancel` | `room_cancel` | host | 10/min | best-effort cart flush |
| `GET orders/{id}` | `order_get` | member | 60/min | lookup only while placing |
| `GET orders/{id}/payment-status` | `order_payment_status` | host | 30/min | at most 1 per 5 s |
| `GET orders/{id}/track` | `order_track` | member | 12/min | at most 1 per 10 s per order |
| `GET orders/{id}/split` | `order_split` | member | 60/min | no |
| `POST orders/{id}/split/{member_id}/mark-paid` | `order_split_mark_paid` | member or host | 30/min | no |
| `PUT orders/{id}/split/host-vpa` | `order_split_host_vpa` | host | 10/min | no |
| `GET marshal/queue` | `marshal_queue` | marshal/admin | 60/min | no |
| `POST marshal/handover` | `marshal_handover` | marshal/admin | 30/min, plus 10 wrong codes per 10 min per drop | no |

`GET me/export` adds a `drop` object (rooms, lines, orders, split shares, the caller's own UPI ID). `DELETE me` cancels hosted rooms that are not yet placing, and tries to flush the Swiggy cart, before revoking Swiggy.

## M1 management commands
- `generate_drops`: create drop windows from break slots. Run daily.
- `lock_due_rooms [--sync]`: lock rooms past cut-off (rooms also lock lazily on read). Run every minute.
- `reconcile_placements`: look up, never re-send, placements with an unknown outcome. Run every minute.
- `purge_expired` also drops expired confirmation tokens, payment echo fields, pickup codes (24 h after handover), rooms after 90 days and drop windows after 180 days.

## M3 Fest Mode (`fest` app)
Schemas and problem types: `docs/api-contract-m3.md`. All endpoints need a session; POSTs need CSRF.

| Method and path | operationId | Auth | Rate limit | Idempotency-Key |
|---|---|---|---|---|
| `GET fest/events/{slug}` | `fest_event_get` | auth | 60/min | |
| `POST fest/events/{slug}/pass` | `fest_pass_register` | auth | 10/h | natural (201 new, 200 existing) |
| `GET fest/passes/me` | `fest_passes_me` | auth | 60/min | |
| `POST fest/passes/verify` | `fest_pass_verify` | volunteer/marshal/admin | 120/min | |
| `GET fest/vendors` | `fest_vendors` | auth | 60/min | |
| `POST fest/preorders` | `fest_preorder_create` | auth | 10/h | required |
| `GET fest/preorders/me` | `fest_preorders_me` | auth | 60/min | |
| `POST fest/preorders/{id}/cancel` | `fest_preorder_cancel` | owner, before cut-off | 10/h | |
| `GET fest/marshal/queue?slot_id=` | `fest_marshal_queue` | marshal/admin | 60/min | |
| `POST fest/marshal/handover` `{slot_id, code}` | `fest_marshal_handover` | marshal/admin | 30/min, 10 wrong codes per 10 min | |
| `GET scenes/nearby` | `scenes_nearby` | auth + Swiggy | 30/min | |
| `GET scenes/events/{id}` | `scenes_event_get` | auth + Swiggy | 30/min | |
| `POST scenes/cart` | `scenes_cart_create` | auth + Swiggy | 10/min | optional |
| `POST scenes/confirmation` | `scenes_confirmation` | auth | 5/min | |
| `POST scenes/order` | `scenes_order_place` | auth + Swiggy | 5/min | required |
| `GET scenes/orders/{id}` | `scenes_order_get` | owner | 60/min | |
| `GET scenes/orders/{id}/payment-status` | `scenes_order_payment_status` | owner + Swiggy | 30/min (upstream at most 1 per 5 s) | |
| `GET dineout/search?q=&offset=` | `dineout_search` | auth + Swiggy | 30/min | |
| `GET dineout/{id}/slots?date=` | `dineout_slots` | auth + Swiggy | 30/min | |
| `POST dineout/confirmation` | `dineout_confirmation` | auth + Swiggy | 5/min | |
| `POST dineout/book` | `dineout_book` | auth + Swiggy | 5/min | required |
| `GET bookings/me` | `bookings_me` | auth | 60/min | |

Differences from the contract:
- Food-court handover is at `fest/marshal/*`; `marshal/queue` and `marshal/handover` are unchanged (no `kind=fest_preorder`).
- `POST fest/preorders/{id}/cancel` is an addition (problem `preorder-not-active`).
- `ScenesPaymentOut` adds `upi_qr_value`, so the QR survives a reload while the payment is pending.
- `GET me/export` adds a `fest` object. `purge_expired` covers bookings (30 days), passes and pre-orders (90 days after the event) and pickup ciphertexts (24 h after collection).
- `manage.py fest_keygen` prints a signing-key line. `seed_demo` also seeds Trinity 2027 and `volunteer1@example.edu`.
