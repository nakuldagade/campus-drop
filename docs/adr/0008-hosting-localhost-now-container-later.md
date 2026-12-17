# ADR 0008: Hosting (localhost now; Vercel web plus a container API later)

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0 (decision); executed in M5

## Context
- The 22 Dec demo video is recorded on **localhost**. Swiggy allows `http://localhost` redirect URIs without approval.
- Hosted redirect URIs must be HTTPS and registered by emailing builders@swiggy.in.
- After 22 Dec (M5) we need a public staging URL that stays green for 48 h before we request production access.
- Constraints:
  - The UPI `check_payment_status` long-poll takes about 19 s per call (ADR 0007).
  - The retry budget is 30 s (ADR 0006).
  - Supabase runs in its own region. Swiggy runs in Mumbai with a Singapore failover (M0 plan finding 9).

## Decision
1. **Now (M0 to M4):** everything runs on localhost.
   - web `:5173`, api `:8000`, fake-mcp `:8765`.
   - Run either with `docker compose -f infra/docker-compose.yml up` or each app directly.
   - Redirect URI: `http://localhost:8000/api/v1/auth/swiggy/callback`.
2. **Later (M5), default D3:**
   - **Web on Vercel** (static Vite build).
   - **API as a Docker container on Render or Railway** (Fly is acceptable), running uvicorn ASGI, in or near the Mumbai/Singapore region.
   - `CONN_MAX_AGE=60` against the Supabase transaction pooler.
3. **Vercel Python for the API is optional**, with documented limits:
   - Function maximum duration must exceed a single ~19 s payment long-poll plus overhead. Current Vercel per-plan limits are **to confirm at M5**.
   - Cold starts add latency to the OAuth callback; the 120 s code lifetime gives enough margin.
   - `CONN_MAX_AGE=0`, and the in-process `tools/list` cache (ADR 0005) is lost between invocations.
4. **Cookies across sites.** If web and API are on different sites (for example `*.vercel.app` and `*.onrender.com`):
   - The session and CSRF cookies must be `SameSite=None; Secure`.
   - `CSRF_TRUSTED_ORIGINS` and the CORS allowlist must be the exact web origin, and `CSRF_COOKIE_DOMAIN` must suit the API host.
   - The frontend cannot read a cross-site `csrftoken` cookie, so `GET auth/csrf` must **return the token in the JSON body**. The contract already does this.
   - **Preferred alternative:** serve both under one site (a custom domain with `app.` and `api.` subdomains, or a Vercel rewrite that proxies `/api/*` to the container). That keeps `SameSite=Lax` and avoids third-party-cookie blocking in Safari and Chrome.
5. Each hosted environment needs its own HTTPS redirect URI registration with Swiggy and its own DCR client row (ADR 0004).

## Alternatives
- **API on Vercel Python only.** Simple, one vendor, but timeouts, cold starts and no process cache. Kept as a fallback.
- **Single VM (Lightsail, EC2).** More operational work: TLS, patching and process supervision.
- **Expose localhost through a tunnel for judges.** Rejected: an unstable URL, and the redirect URI must still be registered.

## Consequences
- Settings must expose `SESSION_COOKIE_SAMESITE`, `CSRF_COOKIE_SAMESITE`, `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE` through env, with prod defaults `Secure=True`.
- `prod` fails to boot if `FRONTEND_ORIGIN`, `CSRF_TRUSTED_ORIGINS`, `SWIGGY_OAUTH_REDIRECT_URI` (HTTPS) or the secrets are missing.
- Cross-site cookies are increasingly blocked by browsers. The same-site proxy option should be chosen if the free tiers allow it.
- Data residency for the API host and for Supabase is recorded in `docs/privacy.md` (M4).
