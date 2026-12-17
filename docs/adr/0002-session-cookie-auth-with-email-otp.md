# ADR 0002: Session-cookie auth with email OTP

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
Only SVKM students may sign in. The pilot tenant domain is `svkmmumbai.onmicrosoft.com` (BUILD_PROMPT §6.1, D1). The browser talks only to our API, and no token may reach JavaScript. We need passwordless sign-in that works on localhost for the 22 Dec video and can be hardened for hosting later.

## Decision
**Session cookies (Django sessions) plus a 6-digit email OTP.**

Domain allowlist:
- `COLLEGE_EMAIL_DOMAINS` is a comma-separated list. Entries are trimmed and lower-cased.
- The email is lower-cased. The part after the last `@` must **exactly equal** one entry. Subdomains do not match: `x.svkmmumbai.onmicrosoft.com` is rejected.
- Dev settings (`config.settings.dev`) also allow `example.edu` for seeded demo users. Prod and test settings do not add it implicitly.
- The UI hint is "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)".

OTP:
- 6 digits from `secrets`. Valid for 10 min, at most 5 verify attempts per code, single use.
- Stored as `HMAC-SHA256(HASH_PEPPER, otp_id || code)`. The email is stored only as `HMAC-SHA256(HASH_PEPPER, email)`. Codes are compared in constant time.
- A new code invalidates earlier unconsumed codes for that email. There is a 60 s resend cooldown.
- Limits: 5 starts per hour per email (counted from `EmailOTP` rows, so the DB is authoritative) and 20 per hour per IP. Verify is limited to 30 per hour per IP.
- Verify is sign-in and sign-up in one step. It creates the user on first success, writes the initial consent rows (essential granted, analytics not granted, current `CONSENT_VERSION`) and calls `login()`, which rotates the session key.

Sessions and CSRF:
- Cookie `sessionid`: `HttpOnly`, `SameSite=Lax`, `Secure` in prod. `SESSION_COOKIE_AGE` is 7 days.
- Lax, not Strict, is required: the Swiggy OAuth callback is a top-level cross-site GET navigation that must carry the session (ADR 0004).
- `NinjaAPI(csrf=True)`. The `csrftoken` cookie is readable by JS and is sent back as `X-CSRFToken` on unsafe methods. `GET /api/v1/auth/csrf` sets the cookie.
- `CSRF_TRUSTED_ORIGINS` and the CORS allowlist contain only `FRONTEND_ORIGIN` (`http://localhost:5173`), with credentials allowed.
- Locally, `localhost:5173` and `localhost:8000` are the same site, so Lax cookies flow with `credentials: "include"`.

Mail transport:
- Dev uses **Gmail SMTP** (`smtp.gmail.com:587`, STARTTLS, App Password, `DEFAULT_FROM_EMAIL` equal to the Gmail address), configured in the local `.env`. This was the team's choice.
- `django.core.mail.backends.console.EmailBackend` is the fallback and the default in `.env.example`.
- Tests use the locmem backend.
- If SMTP fails, `auth/email/start` returns 503 `email-unavailable`. The code is never logged.

Rate limiting storage:
- django-ratelimit needs a shared cache. M0 uses Django `DatabaseCache` on Supabase (`createcachetable`), because there is no Redis.

Rate-limit assumptions (M0 review):
- **Per-IP limits are abuse-level only (200/h for OTP start and verify).** Students share campus NAT addresses, so a tight per-IP cap would lock out a whole lab. The real controls are per-email (5 starts/h, 60 s cooldown) and the per-code attempt counter (5 wrong tries lock the code).
- **Client IP** comes from `core.ratelimit.client_ip`: `REMOTE_ADDR` unless `TRUSTED_PROXY_COUNT` > 0, in which case the Nth entry from the right of `X-Forwarded-For`. The same function feeds django-ratelimit (`RATELIMIT_IP_META_KEY`) and the OTP IP hash.
- **Accepted for the pilot:** `DatabaseCache.incr` is not atomic under concurrency, so a burst can slip a few requests past a ratelimit window. OTP guessing is unaffected because attempts are counted on the locked `EmailOTP` row.
- **OTP mail is sent after the DB commit.** If SMTP fails the row is deleted and the caller gets 503; codes invalidated by that start stay invalidated.

**Later upgrade, not built in M0:** "Sign in with Microsoft" (Entra ID OAuth/OIDC, single tenant).
- It would replace OTP mail delivery and prove tenant membership directly.
- It needs an app registration in the SVKM tenant, which an admin must approve.

## Alternatives
- **JWT in localStorage or a non-HttpOnly cookie.** Rejected: XSS-readable, and revocation is harder.
- **Magic links.** Rejected for M0: Microsoft 365 link scanners ("Safe Links") pre-fetch URLs and can consume single-use links.
- **Entra ID now.** Deferred: it needs tenant admin consent we cannot get by 22 Dec.
- **Transactional provider (Resend, Brevo) in dev.** Not chosen: the team chose Gmail SMTP. It remains the prod option (D4).

## Consequences
- **Risk: Microsoft 365 tenant mail filtering may quarantine or junk OTP mail sent from a consumer Gmail address** (no domain alignment for SPF, DKIM or DMARC with our sender). Mitigations:
  - The console backend fallback lets the demo run without mail.
  - Seeded `@example.edu` users in dev.
  - Copy that says "check Junk/Quarantine".
  - A transactional provider on an owned domain before any hosted pilot.
- Gmail sending limits and App Password requirements (2-Step Verification) apply. The credentials live only in `.env`.
- Cross-site hosting (web and API on different sites) must change cookies to `SameSite=None; Secure`. See ADR 0008.
- The frontend must call `GET auth/csrf` once before its first unsafe request.
