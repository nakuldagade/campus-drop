# Deploying everything on Vercel (web and API)

An alternative to the Render setup in `DEPLOY.md`. The Django API runs as one Vercel Python function, and
the web app proxies `/api/v1/*` to it, so the browser only ever talks to one origin. Verified end to end:
sign-in email code, database readiness and a 58 MB function bundle.

The fake MCP server cannot run on Vercel (it keeps state in memory). Use `MCP_MODE=live` on Vercel, or keep
the fake MCP on Render and point `SWIGGY_MCP_BASE` at it.

## Two Vercel projects

| Project | Upload from | Notes |
| --- | --- | --- |
| `campus-drop-api` | `apps/api` | `api/index.py` exposes the ASGI app; `vercel.json` routes every path to it |
| `campus-drop-web` | repo root | Vite app in `apps/web`; needs the root so `packages/` is available |

Leave "Root Directory" empty when you deploy with the CLI (`vercel deploy --prod` from the folder). Turn
**Vercel Authentication off** for both projects, or students must sign in to Vercel to see the app.

## Web project: set this before the first build

`VITE_API_BASE_URL=/api/v1` must be a **project environment variable** (Production and Preview).
`build.env` in `apps/web/vercel.json` is not applied, and without it the app falls back to
`http://localhost:8000/api/v1`. The page then loads but every API call is blocked by the browser, and
sign-in shows "You appear to be offline".

`apps/web/vercel.json` rewrites `/api/v1/:path*` to the API project's address. Change the destination to
your own API domain.

## API project: environment variables

Required by `config.settings.prod` (it refuses to boot without them): `DJANGO_SECRET_KEY`,
`ALLOWED_HOSTS`, `FRONTEND_ORIGIN`, `CSRF_TRUSTED_ORIGINS`, `SWIGGY_OAUTH_REDIRECT_URI`,
`SWIGGY_MCP_BASE`, `MCP_MODE`, `FERNET_KEYS`, `HASH_PEPPER`, `CONFIRMATION_TOKEN_SECRET`,
`FEST_PASS_SIGNING_KEYS`, `DATABASE_URL`, `DIRECT_DATABASE_URL`.

Also set `DJANGO_SETTINGS_MODULE=config.settings.prod`, `TRUSTED_PROXY_COUNT=2`, the email settings
(`EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`DEFAULT_FROM_EMAIL`) and `COLLEGE_EMAIL_DOMAINS`.

`ALLOWED_HOSTS` must list every hostname the API is reached on. Through the web rewrite, Django sees the
API project's own domain. Store secrets as **Sensitive** variables and generate them with
`scripts/gen-prod-secrets.sh`.

## Database

Run migrations and seed once from a laptop against the Supabase direct (or session pooler) string:

```
DJANGO_SETTINGS_MODULE=config.settings.dev DB_USE_DIRECT=true \
  DATABASE_URL=<direct> DIRECT_DATABASE_URL=<direct> \
  uv run python manage.py migrate && uv run python manage.py seed_demo
```

## Real Swiggy

Register `https://<web-domain>/api/v1/auth/swiggy/callback` with Swiggy (builders@swiggy.in) before
"Connect Swiggy" can work. Live order tools stay human-only.

## Windows note

If the clone path is very deep, Windows may fail to check out a few long-named files (for example the
`core` migration `0005_remove_role_core_role_valid_...` and one Copilot eval recording). Run
`git config core.longpaths true` and clone to a short path such as `C:\src\campus-drop`.
