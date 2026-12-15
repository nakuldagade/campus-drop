# M0 API contract and data model

- Status: agreed contract for M0 (2026-12-15). Backend and frontend build against it in parallel.
- Base path: `/api/v1`. OpenAPI: `/api/v1/openapi.json`; docs at `/api/docs` (dev only).
- Related ADRs: 0002 (auth), 0003 (DB), 0004 (OAuth), 0005 (MCP client), 0006 (errors), 0007 (polling), 0008 (hosting).

## 1. Conventions

### JSON and types
- JSON keys are snake_case. IDs are UUID strings.
- Timestamps are RFC 3339 with offset, sent in UTC (`2026-12-15T06:30:00Z`); the UI converts them to IST.
- Times of day are `"HH:MM"` in the campus timezone (`Asia/Kolkata`).
- Money fields end in `_paise` and are integers. M0 has none.
- `operationId` values below are fixed so that `packages/api-client` names stay stable (Ninja `operation_id=`).

### Auth, CSRF and CORS
- Auth is a Django session cookie (`sessionid`: HttpOnly, SameSite=Lax, Secure in prod).
  - **auth** = a signed-in user is required, otherwise 401 `unauthenticated`.
  - **anon** = no session needed.
- CSRF applies to every unsafe method (POST, PATCH, DELETE), including anonymous ones.
  - The client sends `X-CSRFToken: <token>` and uses `credentials: "include"`.
  - The token comes from `GET auth/csrf`.
  - After `auth/email/verify` the token rotates; the new value is in the response body.
- CORS and CSRF trusted origins contain only `FRONTEND_ORIGIN`, with credentials allowed.

### Correlation and rate limits
- Every response carries `X-Request-ID`.
  - An incoming `X-Request-ID` matching `^[A-Za-z0-9-]{8,64}$` is echoed back; otherwise the server generates a UUID4.
  - The same value is the problem `correlation_id`.
- Rate limits are counted per user (signed in) or per IP (anon). A 429 includes a `Retry-After` header (seconds) and `retry_after_seconds` in the body.
- Every Swiggy-derived response, and every response containing personal data, carries `Cache-Control: no-store`.

### Errors: RFC 7807 `application/problem+json`
```jsonc
{
  "type": "urn:campus-drop:problem:<slug>",
  "title": "Short human title",
  "status": 422,
  "detail": "User-safe explanation (never upstream payloads, tokens, stack traces)",
  "correlation_id": "4f1c…",
  "errors": [{ "loc": ["body", "email"], "msg": "…", "type": "…" }],   // validation-error only
  "retry_after_seconds": 30,                                          // 429 / 503 when applicable
  "report_id": "…"                                                    // swiggy-tool-error only, if Swiggy gave one
}
```

Problem catalogue (slug → HTTP status):

| Slug | Status | When |
|---|---|---|
| `validation-error` | 422 | Schema or field validation failed (replaces Ninja's default 422 body) |
| `unauthenticated` | 401 | No or expired session |
| `csrf-failed` | 403 | Missing or invalid CSRF token or origin |
| `forbidden` | 403 | Role check failed |
| `account-disabled` | 403 | `is_active=false` |
| `not-found` | 404 | Unknown route or resource (also dev routes when not DEBUG) |
| `rate-limited` | 429 | Our own limit exceeded |
| `email-domain-not-allowed` | 422 | Domain not in `COLLEGE_EMAIL_DOMAINS` |
| `otp-invalid` | 400 | Wrong, expired, consumed or unknown code (deliberately one generic type) |
| `otp-attempts-exceeded` | 429 | 5 wrong attempts on the current code; request a new one |
| `otp-cooldown` | 429 | Resend within 60 s |
| `email-unavailable` | 503 | Mail transport failed |
| `swiggy-not-connected` | 409 | The endpoint needs an active Swiggy connection |
| `swiggy-reauth-required` | 409 | 401 after refresh, 419, `invalid_grant`, or a vault decrypt failure. The connection is now revoked |
| `swiggy-scope-insufficient` | 409 | 403 / -32003 |
| `swiggy-rate-limited` | 503 | Upstream 429 / -32000 that does not fit the retry budget |
| `swiggy-upstream-error` | 502 | Upstream 5xx / -32603 / transport failure after retries; discovery or DCR failure |
| `swiggy-timeout` | 504 | 30 s budget exhausted |
| `swiggy-request-rejected` | 502 | Upstream 4xx or local schema failure (our defect) |
| `swiggy-tool-unavailable` | 503 | A required tool is missing from the user's `tools/list` |
| `swiggy-tool-error` | 422 | `isError` or `success:false` (terminal). `detail` is mapped copy |
| `idempotency-key-reused` | 422 | Same key, different request body (M1+) |
| `idempotency-in-progress` | 409 | Same key still processing (M1+) |
| `internal-error` | 500 | Unhandled. Generic detail only |

### Idempotency
- `Idempotency-Key` (1–128 chars `[A-Za-z0-9_-]`) is honoured on POSTs that **create** resources.
- It is stored as `(user, key) → (request_hash, status, response)` for 24 h:
  - A replay with the same body returns the stored response.
  - A different body returns 422 `idempotency-key-reused`.
  - A request whose first call is still running returns 409 `idempotency-in-progress`.
- **No M0 endpoint creates a user-owned resource by POST**, so none requires the header. M0 builds and unit-tests the mechanism, which is first used by `POST rooms`, `.../confirmation` and `.../place` in M1.
- M0 POSTs are idempotent by design:
  - `logout` and `swiggy/disconnect` are no-ops when repeated.
  - `email/start` is guarded by the cooldown.
  - `email/verify` codes are single use.

## 2. Shared schemas

```ts
type UUID = string; type DateTime = string;

type DietPreference = "veg" | "jain" | "eggetarian" | "non_veg" | "high_protein";
// At most one of veg | jain | eggetarian | non_veg; high_protein combines with any. No duplicates.

type RoleName = "marshal" | "admin";

interface SectionSummary { id: UUID; code: string; name: string; campus_code: string; is_demo: boolean }

interface ConsentState { granted: boolean; version: string; updated_at: DateTime }
interface ConsentsOut { essential: ConsentState /* granted always true */; analytics: ConsentState }

interface MeOut {
  id: UUID;
  email: string;                    // lower-cased; returned only to its owner
  display_name: string | null;
  section: SectionSummary | null;
  diet_preferences: DietPreference[];
  roles: RoleName[];
  consents: ConsentsOut;
  swiggy_connected: boolean;
  profile_complete: boolean;        // display_name && section set
  created_at: DateTime;
}
```

## 3. Endpoints

| # | Method and path | operationId | Auth | CSRF | Rate limit |
|---|---|---|---|---|---|
| 0 | `GET auth/csrf` | `auth_csrf` | anon | no | 60/min/IP |
| 1 | `POST auth/email/start` | `auth_email_start` | anon | yes | 5/h/email, 20/h/IP |
| 2 | `POST auth/email/verify` | `auth_email_verify` | anon | yes | 30/h/IP, plus 5 attempts/code |
| 3 | `POST auth/logout` | `auth_logout` | anon or auth | yes | 30/min/IP |
| 4 | `GET me` | `me_get` | auth | no | 120/min/user |
| 5 | `PATCH me` | `me_update` | auth | yes | 30/min/user |
| 6 | `GET me/export` | `me_export` | auth | no | 5/h/user |
| 7 | `DELETE me` | `me_delete` | auth | yes | 3/h/user |
| 8 | `GET campus/sections` | `campus_sections_list` | auth | no | 60/min/user |
| 9 | `GET swiggy/connect` | `swiggy_connect` | auth | no | 10/min/user |
| 10 | `GET auth/swiggy/callback` | `swiggy_oauth_callback` | session (browser navigation) | no (`state` is the CSRF guard) | 20/min/IP |
| 11 | `GET swiggy/status` | `swiggy_status` | auth | no | 60/min/user |
| 12 | `POST swiggy/disconnect` | `swiggy_disconnect` | auth | yes | 10/min/user |
| 13 | `GET dev/swiggy/tools` | `dev_swiggy_tools` | auth, Swiggy connected, DEBUG only | no | 10/min/user (6/min with `refresh=true`) |
| 14 | `GET healthz` | `healthz` | anon | no | none |
| 15 | `GET readyz` | `readyz` | anon | no | none |

Endpoint 0 is a **contract addition**. It is needed because CSRF is enforced on anonymous POSTs and because cross-site hosting cannot read the cookie (ADR 0008).

### 0. `GET auth/csrf`
- 200: `{ csrf_token: string }`. It also sets the `csrftoken` cookie.

### 1. `POST auth/email/start`
- In: `{ email: string }`. Must be a valid email of at most 254 characters, trimmed and lower-cased server-side.
- 202: `{ status: "sent", expires_in_seconds: 600, resend_after_seconds: 60 }`.
- Behaviour:
  - Creates an `EmailOTP` row and invalidates older unconsumed codes for the email.
  - Sends mail through the configured backend.
  - Never logs the code or the clear-text email.
- Errors:
  - 422 `validation-error`
  - 422 `email-domain-not-allowed` (detail: "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)")
  - 429 `otp-cooldown` or `rate-limited`
  - 503 `email-unavailable`

### 2. `POST auth/email/verify`
- In: `{ email: string, code: string /* ^[0-9]{6}$ */ }`.
- 200: `{ me: MeOut, csrf_token: string }`. Sets the `sessionid` cookie; the session key and CSRF token rotate.
- Behaviour:
  - Checks the latest unconsumed, unexpired code for `email_hash`.
  - A wrong code increments `attempts`.
  - On success: marks the code consumed, gets or creates the `User`, writes the initial consents on first sign-up, and calls `login()`.
- Errors:
  - 422 `validation-error`, `email-domain-not-allowed`
  - 400 `otp-invalid`
  - 429 `otp-attempts-exceeded`, `rate-limited`
  - 403 `account-disabled`

### 3. `POST auth/logout`
- No body.
- 204. Flushes the session. It does **not** disconnect Swiggy, and it is a no-op when not signed in.

### 4. `GET me`
- 200: `MeOut`.
- Errors: 401 `unauthenticated`.

### 5. `PATCH me`
- In: all fields optional; an absent field is unchanged.
  ```ts
  { display_name?: string;            // 1–60 chars after trim; no control chars
    section_id?: UUID | null;         // must reference an active Section
    diet_preferences?: DietPreference[];
    consents?: { analytics: boolean } } // essential is not settable
  ```
- 200: `MeOut`.
- Behaviour: a changed `consents.analytics` appends a `Consent` row with `CONSENT_VERSION` and a timestamp. An unchanged value appends nothing.
- Errors:
  - 422 `validation-error`, for an unknown or inactive `section_id`, conflicting base diets, unknown fields, or any `essential` key
  - 401

### 6. `GET me/export`
- 200 `application/json` with `Content-Disposition: attachment; filename="campus-drop-export-YYYYMMDD.json"`:
  ```ts
  { export_version: "1"; generated_at: DateTime;
    user: { id: UUID; email: string; display_name: string | null; created_at: DateTime; last_login: DateTime | null };
    profile: { section: SectionSummary | null; diet_preferences: DietPreference[] };
    roles: RoleName[];
    consents_history: { purpose: "essential" | "analytics"; granted: boolean; version: string; created_at: DateTime }[];
    swiggy_connection: { connected: boolean; connected_at: DateTime | null; expires_at: DateTime | null;
                         scope: string | null; revoked_at: DateTime | null } | null;   // never tokens
    audit_events: { correlation_id: UUID; event: string; server: string | null; tool: string | null;
                    status: "ok" | "error"; duration_ms: number; created_at: DateTime }[];   // last 90 days
    swiggy_data_note: string }   // "Data held by Swiggy is available from the Swiggy app."
  ```
- Errors: 401, 429.

### 7. `DELETE me`
- No body. The UI asks the user to confirm by typing their email.
- 204.
- Behaviour, in order:
  1. Swiggy disconnect: best-effort upstream `POST /auth/logout`, then tokens are wiped.
  2. Delete the `User`. This cascades to Role, Consent, SwiggyConnection, OAuthState and IdempotencyRecord.
  3. Delete `AuditEvent` rows by `hashed_user` and `EmailOTP` rows by `email_hash`.
  4. Flush the session.
- Upstream logout failure does not block deletion. It is audited as `oauth.logout` status `error`, and that audit row is anonymous and has no `hashed_user`.
- Errors: 401, 429.

### 8. `GET campus/sections`
- 200:
  ```ts
  { sections: { id: UUID; code: string; name: string; is_demo: boolean;
                campus: { id: UUID; code: string; name: string };
                break_slots: { weekday: 0|1|2|3|4|5|6 /* 0 = Monday */; start_time: "HH:MM"; end_time: "HH:MM" }[] }[] }
  ```
- Only active sections are returned, sorted by campus code and then section code.
- `is_demo=true` sections must be labelled "Demo data" in the UI.
- Errors: 401.

### 9. `GET swiggy/connect`
- Query: `return_to?: string`.
  - Default `/profile`.
  - Must match `^/(?!/)[A-Za-z0-9/_-]{0,200}$`: a relative app path only, never a URL.
- 200: `{ authorize_url: string, expires_at: DateTime }`. `expires_at` is the state expiry, now + 10 min.
- The frontend does `window.location.assign(authorize_url)`.
- Behaviour:
  - Discovery, plus DCR if this environment has no client yet.
  - Creates an `OAuthState` (PKCE S256) bound to the user.
  - Allowed while already connected; a successful callback replaces the tokens.
- Errors:
  - 401
  - 422 `validation-error` (bad `return_to`)
  - 429
  - 502 `swiggy-upstream-error` (discovery or DCR failure)

### 10. `GET auth/swiggy/callback`
- This URL must equal `SWIGGY_OAUTH_REDIRECT_URI` exactly.
- Query: `code?`, `state?`, `error?`, `error_description?`. `error_description` is never reflected or logged.
- The response is always **302**, and only to these destinations built from `FRONTEND_ORIGIN`:

| Outcome | Location |
|---|---|
| Success | `{FRONTEND_ORIGIN}{state.return_to}?swiggy=connected` |
| Failure | `{FRONTEND_ORIGIN}/profile?swiggy=error&reason={reason}` |
| No session at callback | `{FRONTEND_ORIGIN}/signin?swiggy=error&reason=not_signed_in` |

- `reason` values:
  - `access_denied`: `error` param present
  - `state_invalid`: missing, unknown, consumed, or belongs to another user
  - `state_expired`
  - `exchange_failed`: token endpoint 4xx
  - `upstream_unavailable`: 5xx or timeout
  - `not_signed_in`
- `return_to` comes only from the stored `OAuthState`, never from the callback query.
- Behaviour:
  1. Lock the state row by hash.
  2. Validate it and mark it consumed.
  3. Exchange the code (JSON body).
  4. Encrypt and store the tokens, with `expires_at = now + expires_in`.
  5. Audit `oauth.connect`.

### 11. `GET swiggy/status`
- 200: `{ connected: boolean, connected_at: DateTime | null, expires_at: DateTime | null, scope: string | null }`.
  - `scope` is space-delimited, as granted.
  - Tokens, client ids and hashes are **never** included. There is no upstream call.
  - `connected=false` covers "never connected" and "revoked". `expires_at` may be in the past; the next tool call refreshes it.
- Errors: 401.

### 12. `POST swiggy/disconnect`
- No body.
- 200: `{ connected: false, upstream_revoked: boolean }`.
- Behaviour: upstream `POST /auth/logout` (body to confirm against live). Then tokens are wiped and `revoked_at`/`revoked_reason="user_disconnect"` are set in one transaction.
- When already disconnected, returns `{connected:false, upstream_revoked:false}`.
- Errors: 401, 429.

### 13. `GET dev/swiggy/tools` (dev only)
- The router is mounted **only when `DEBUG=True`**. Otherwise the path returns 404 `not-found`, exactly like an unknown route, and is absent from the OpenAPI.
- Query: `server?: "food" | "im" | "dineout" | "scenes"` (default: all four), `refresh?: boolean` (default `false`; bypasses the 10 min registry cache).
- 200:
  ```ts
  { mode: "fake" | "live"; generated_at: DateTime;
    servers: { server: "food" | "im" | "dineout" | "scenes";
               status: "ok" | "error";
               cached: boolean; fetched_at: DateTime | null; tool_count: number;
               tools: { name: string; title: string | null; description: string | null;
                        input_schema: Record<string, unknown>;
                        output_schema: Record<string, unknown> | null;
                        annotations: Record<string, unknown> | null }[];
               error: { type: string; title: string } | null }[] }   // per-server failure, no upstream payload
  ```
- One failing server does not fail the request: it reports `status:"error"`.
- Errors:
  - 401
  - 409 `swiggy-not-connected`
  - 409 `swiggy-reauth-required` (refresh failed, so the whole request fails)
  - 429
- Read-only: it only ever calls `tools/list`.

### 14. `GET healthz`
- 200: `{ status: "ok" }`. The process is alive; there is no DB or network check.

### 15. `GET readyz`
- 200 or 503: `{ status: "ready" | "not_ready", mcp_mode: "fake" | "live", checks: { database: "ok" | "fail", mcp_base: "ok" | "fail" } }`.
- `database`: `SELECT 1`. `mcp_base`: DNS plus TCP/TLS connect to the `SWIGGY_MCP_BASE` host, with no tool call. Each check has a 2 s timeout.
- No hostnames or error text are returned. This is not problem+json.

## 4. M0 data model

General rules (supabase-postgres skill):
- Primary keys are `UUIDField(default=uuid4)` (stdlib `uuid7` arrives only in Python 3.14).
- `created_at` / `updated_at` are auto and timezone-aware.
- Status fields use `TextChoices`, a `CheckConstraint` on valid values, and an index on `(status, created_at)`.
- Ciphertext is `BinaryField` written by `swiggy/vault.py` (MultiFernet).
- `*_hash` fields are `CHAR(64)` hex `HMAC-SHA256(HASH_PEPPER, value)` from `swiggy/hashing.py`.
- RLS is enabled with no policies on every table (ADR 0003).
- No table stores full Swiggy responses.

### core

| Model | Fields | Constraints and indexes |
|---|---|---|
| **User** (`AUTH_USER_MODEL`, `AbstractBaseUser` + `PermissionsMixin`, `USERNAME_FIELD="email"`) | `id` uuid; `email` Email(254), lower-cased; `display_name` Char(60) blank; `section` FK campus.Section null, `SET_NULL`; `diet_preferences` ArrayField(Char(16), choices DietPreference) default `[]`; `is_active` bool default true; `is_staff` bool; `last_login`; `password` (unusable for students; staff use admin); `created_at`; `updated_at` | Unique `Lower(email)` (`core_user_email_ci_uniq`); Check `email = lower(email)`; Check `diet_preferences <@ ARRAY['veg','jain','eggetarian','non_veg','high_protein']`. Base-diet exclusivity is enforced in the schema and service |
| **Role** | `id`; `user` FK User `CASCADE`; `role` TextChoices `marshal`/`admin`; `granted_by` FK User null `SET_NULL`; `created_at` | Unique `(user, role)`; Check role in choices |
| **Consent** (append-only) | `id`; `user` FK User `CASCADE`; `purpose` TextChoices `essential`/`analytics`; `granted` bool; `version` Char(32) (`CONSENT_VERSION`); `created_at` | Check purpose in choices; Check `purpose <> 'essential' OR granted`; Index `(user, purpose, -created_at)` |
| **EmailOTP** | `id`; `email_hash` Char(64); `code_hash` Char(64) (HMAC over `id‖code`); `ip_hash` Char(64); `attempts` PositiveSmallInt default 0; `expires_at`; `consumed_at` null; `invalidated_at` null; `created_at` | Check `attempts BETWEEN 0 AND 5`; Check `expires_at > created_at`; Index `(email_hash, -created_at)`, `(ip_hash, created_at)`, `(created_at)` for purge after 1 day |
| **IdempotencyRecord** | `id`; `user` FK User `CASCADE`; `key` Char(128); `method` Char(8); `path` Char(255); `request_hash` Char(64) (SHA-256 of canonical body); `status` TextChoices `in_progress`/`completed`; `response_status` PositiveSmallInt null; `response_body` JSONB null (our own response only); `expires_at`; `created_at` | Unique `(user, key)`; Check status in choices; Check `status <> 'completed' OR response_status IS NOT NULL`; Index `(status, created_at)`, `(expires_at)` for purge after 24 h |
| **AuditEvent** (payload-free) | `id`; `correlation_id` uuid; `event` Char(64) (`mcp.call`, `mcp.tools_list`, `oauth.connect`, `oauth.refresh`, `oauth.logout`, `auth.login`, `account.delete`); `server` Char(16) blank; `tool` Char(64) blank; `hashed_user` Char(64) blank; `status` TextChoices `ok`/`error`; `error_class` Char(64) blank; `duration_ms` PositiveInt; `created_at` | Check status in choices; Index `(status, created_at)`, `(hashed_user, created_at)`, `(correlation_id)`, `(created_at)` for purge after 90 days. No FK to User (deleted by hash on `DELETE me`) |

### swiggy

| Model | Fields | Constraints and indexes |
|---|---|---|
| **SwiggyOAuthClient** (one per environment) | `id`; `issuer` URL(255); `redirect_uri` URL(255); `client_id` Char(255); `client_secret_ct` Binary null (only if DCR returns one); `registered_at`; `created_at`; `updated_at` | Unique `(issuer, redirect_uri)` |
| **SwiggyConnection** | `id`; `user` OneToOne User `CASCADE`; `oauth_client` FK `PROTECT`; `status` TextChoices `active`/`revoked`; `access_token_ct` Binary null; `refresh_token_ct` Binary null; `scope` Char(255) blank; `expires_at` null; `connected_at`; `last_refreshed_at` null; `swiggy_user_hash` Char(64) blank; `revoked_at` null; `revoked_reason` TextChoices blank (`user_disconnect`, `account_deleted`, `invalid_grant`, `session_revoked`, `decrypt_failed`); `created_at`; `updated_at` | Check status in choices; Check revoked_reason in choices or blank; Check `(status='active' AND access_token_ct IS NOT NULL AND expires_at IS NOT NULL AND revoked_at IS NULL) OR (status='revoked' AND access_token_ct IS NULL AND refresh_token_ct IS NULL AND revoked_at IS NOT NULL)`; Index `(status, created_at)`, `(status, expires_at)` |
| **OAuthState** | `id`; `user` FK User `CASCADE`; `oauth_client` FK `CASCADE`; `state_hash` Char(64); `code_verifier_ct` Binary; `redirect_uri` URL(255); `return_to` Char(201) default `/profile`; `expires_at` (created + 10 min); `consumed_at` null; `created_at` | Unique `state_hash`; Check `expires_at > created_at`; Index `(user, -created_at)`, `(expires_at)` for purge after 1 day |

### campus (models, admin and `seed_demo` only in M0)

| Model | Fields | Constraints and indexes |
|---|---|---|
| **Campus** | `id`; `code` Char(16) (e.g. `DJSCE`); `name` Char(120); `timezone` Char(64) default `Asia/Kolkata`; `is_demo` bool; `created_at`; `updated_at` | Unique `code` |
| **Gate** | `id`; `campus` FK `CASCADE`; `number` PositiveSmallInt; `name` Char(60); `created_at` | Unique `(campus, number)`; Check `number >= 1` |
| **PickupPoint** | `id`; `campus` FK `CASCADE`; `gate` FK Gate `PROTECT`; `name` Char(80); `is_active` bool; `created_at`; `updated_at` | Unique `(campus, name)`. `gate.campus == campus` is enforced in `clean()` and the service |
| **Section** | `id`; `campus` FK `CASCADE`; `code` Char(16); `name` Char(80); `is_demo` bool; `is_active` bool default true; `created_at`; `updated_at` | Unique `(campus, code)`; Index `(campus, is_active)` |
| **BreakSlot** | `id`; `section` FK `CASCADE`; `weekday` PositiveSmallInt (0 = Mon); `start_time` Time; `end_time` Time (campus timezone); `created_at` | Check `weekday BETWEEN 0 AND 6`; Check `end_time > start_time`; Unique `(section, weekday, start_time)` |

`seed_demo` (idempotent) creates:
- Campus DJSCE.
- Gates 1–3, with the pickup point at gate 1.
- 6 sections `DEMO-A`…`DEMO-F` named "Demo Section A" and so on, with `is_demo=true` and staggered weekday breaks.
- `@example.edu` demo users in dev only.

Real sections are entered in admin later.

### Retention (`purge_expired`, daily)
- EmailOTP: 1 day.
- OAuthState: 1 day.
- IdempotencyRecord: 24 h.
- AuditEvent: 90 days.
- Revoked SwiggyConnection: tokens wiped immediately (guaranteed by the check constraint).

## 5. Non-negotiables check (M0)

| Rule | How M0 satisfies it |
|---|---|
| Backend-only external calls | OAuth, MCP and SMTP run only in `apps/api`. The web app receives `authorize_url` at runtime; no Swiggy URL or secret is in the bundle (CI string check) |
| Confirmation tokens / no blind placement retry | No placement in M0. The policy is fixed in ADR 0006, and the explorer calls only `tools/list` |
| Swiggy limits | Not exercised in M0 (no carts). The polling floors are fixed in ADR 0007 |
| DPDP | Hashed identifiers, payload-free `AuditEvent`, opt-in analytics consent with version, export and delete in M0 |
| Brand | No Swiggy data screens in M0 except the dev explorer. It shows "Powered by Swiggy" near the tool list. The concept banner is in the app shell |
| Swiggy-internal dependencies | None new in M0 |
