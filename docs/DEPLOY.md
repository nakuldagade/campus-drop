# Deploying the prototype (Vercel web + Render API, fake Swiggy MCP)

This puts the prototype on public URLs. It runs against the **fake Swiggy MCP server** (a test
double), so it is safe for anyone to click and it must be described that way. Live Swiggy is not
enabled here: it needs a Swiggy-registered HTTPS callback, a real Swiggy sign-in per user, and live
order tools are human-only.

```
Browser --> Vercel (static web + /api/v1 proxy) --> Render: campus-drop-api --> Supabase Postgres
                                                              |
                                                              +--> Render: campus-drop-fake-mcp
```

Why the proxy: session cookies are `SameSite=Lax`. A web app on `*.vercel.app` calling an API on
`*.onrender.com` directly would be cross-site and lose the session. Vercel rewrites `/api/v1/*` to
Render (`apps/web/vercel.json`), so the browser only ever talks to one origin and the web build
uses the relative base `VITE_API_BASE_URL=/api/v1`.

## 0. Before anything: rotate what leaked

These values were pasted into chat or shared outside a secret store. Replace them before using
them anywhere public: the Supabase database password, the Gmail app password, the Gemini and Groq
API keys, and the local Django superuser password. Generate new Fernet, pepper, signing and secret
values for production; do not reuse the local ones.

## 1. Generate production secrets (your terminal, not chat)

```bash
./scripts/gen-prod-secrets.sh
```

Paste each line into the Render dashboard in step 3. Keep a private copy of `FERNET_KEYS` and
`FEST_PASS_SIGNING_KEYS`: losing them locks stored tokens and invalidates fest passes.

## 2. Database (Supabase)

Use the Supabase project you want as production. You need two strings from Project Settings, Database:
the **pooler** string (port 6543) for `DATABASE_URL`, and the **session/direct** string (port 5432)
for `DIRECT_DATABASE_URL`. Migrations run automatically on every API start, on the direct string.

## 3. Render (API and fake MCP)

1. Push this branch, merge it, then in Render choose **New, Blueprint** and pick the repo. It reads
   `render.yaml` and creates `campus-drop-fake-mcp` and `campus-drop-api`.
2. Render prompts for every `sync: false` value. Enter the secrets from step 1, the two database
   strings, the SMTP settings, and the Gemini and Groq keys.
3. For the four values that depend on the Vercel domain (`ALLOWED_HOSTS`, `FRONTEND_ORIGIN`,
   `CSRF_TRUSTED_ORIGINS`, `SWIGGY_OAUTH_REDIRECT_URI`), enter a placeholder now and fix them in step 5.
4. Both services use the `free` plan, which needs no card. It sleeps after 15 minutes without traffic,
   so the first page after idle takes about a minute, and the fake server forgets every OAuth client
   when it sleeps or restarts (see caveats). For a demo that must stay connected, switch both to
   `starter` in `render.yaml` (needs a card, about $7 per service per month).
5. Check `https://campus-drop-api.onrender.com/api/v1/readyz` shows `"status": "ready"` and
   `"mcp_mode": "fake"`. If Render added a suffix to the service names, update `vercel.json`,
   `FAKE_PUBLIC_BASE_URL` and `SWIGGY_MCP_BASE`.

## 4. Vercel (web)

1. Import the repo. Set **Root Directory** to `apps/web` and keep **Include source files outside of
   the Root Directory** on (the web app imports `packages/api-client`).
2. Everything else comes from `apps/web/vercel.json` (build command, output, the API proxy and the
   security headers). Deploy and note the domain, for example `campus-drop-xyz.vercel.app`.

## 5. Close the loop

In Render set, with your real Vercel domain:

| Variable | Value |
|---|---|
| `ALLOWED_HOSTS` | `campus-drop-api.onrender.com,<vercel-domain>` |
| `FRONTEND_ORIGIN` | `https://<vercel-domain>` |
| `CSRF_TRUSTED_ORIGINS` | `https://<vercel-domain>` |
| `SWIGGY_OAUTH_REDIRECT_URI` | `https://<vercel-domain>/api/v1/auth/swiggy/callback` |

Redeploy the API.

## 6. Seed the demo data (once)

The app needs its campus, sections, vendors and fest event. `seed_demo` refuses to run when `DEBUG`
is off, so run it from your laptop against production with the dev settings:

```bash
cd apps/api
DJANGO_SETTINGS_MODULE=config.settings.dev DB_USE_DIRECT=1 \
  DATABASE_URL='<the DIRECT string>' DIRECT_DATABASE_URL='<the DIRECT string>' \
  uv run python manage.py seed_demo
```

## 7. Verify on the live URL

1. `/api/v1/readyz` through the web domain returns `ready`, `fake`, and `copilot` is not `degraded`.
2. Sign in: a code arrives by email (needs a working SMTP setup and an allowed email domain).
3. Profile, Connect Swiggy: it returns to Profile showing "Swiggy connected".
4. Open a room, add items, sync, place a cash-on-delivery order, get a pickup code.

## Known limits (read before showing it to anyone)

- **Sign-in needs real email.** Production refuses the console email backend, and
  `COLLEGE_EMAIL_DOMAINS` limits who may sign in. Visitors without an allowed address cannot get in.
  Decide who gets access (for example, add a domain you control) before sharing the link.
- **The fake server loses its OAuth clients on restart or redeploy.** After that, Connect Swiggy fails
  with "Unknown client" until the stale client row is removed. This is a test-double limit, not a bug
  in live mode.
- **Fake mode is labelled as such in the app. Do not present the hosted app as live Swiggy**, and keep
  the concept label visible.
- **The Swiggy calls panel does not exist in production builds.** Use the recorded video for that.
- **Instamart is provisional** (no live schema yet) and is not part of the demo.
