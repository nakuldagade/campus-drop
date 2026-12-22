# Contributing to Campus Drop

Read `CLAUDE.md` (the rules that apply to every change), then `docs/PROGRESS.md` (what is built,
what is not verified) and `docs/adr/` (why things are the way they are). `BUILD_PROMPT.md` is the
full spec. How the repo was set up for Claude Code is in `docs/BUILD-KIT.md`.

## Set up

You need Python 3.12, uv, Node (see `.nvmrc`), pnpm and a Postgres database (your own Supabase
project, or a local Postgres with `DB_SSLMODE=disable`). Ask no one for their `.env`: copy
`.env.example` to `.env` and fill in your own values. Never commit it.

```powershell
pnpm i
```

From `apps/api` (PowerShell):

```powershell
uv sync
$env:DB_USE_DIRECT="1"; uv run python manage.py migrate; Remove-Item Env:DB_USE_DIRECT
uv run python manage.py seed_demo
uv run python manage.py createsuperuser
```

`seed_demo` refuses to run unless `DEBUG` is on. For Fest passes, run
`uv run python manage.py fest_keygen` and put the line it prints in `FEST_PASS_SIGNING_KEYS`.

## Run (three terminals, from the repo root)

```powershell
cd apps/fake-mcp; uv run python server.py
```

```powershell
cd apps/api; uv run python manage.py runserver 8000
```

```powershell
pnpm -C apps/web dev
```

- Keep `MCP_MODE=fake`. Live order, payment and booking calls are placed by a human only.
- Demo sign-in: `student1@example.edu` to `student6@example.edu`, `marshal1@` and `marshal2@`.
  The sign-in code is printed in the API terminal with the default console email backend.

## Things that catch people out

- **Admin has no styling** under plain `uvicorn`: use `runserver` in development. Production has
  no static file serving for the admin yet (open task).
- **`CONN_MAX_AGE` stays 0.** Under ASGI, persistent connections are not reused and exhaust the
  pooler.
- **A new request header** from the web app must be added to `CORS_ALLOW_HEADERS`. Web tests mock
  the API, so they will not notice.
- **Tests against a remote database are slow** (tens of minutes). A local Postgres or CI is faster.
  Set `TEST_RUN_ID` if two people share a test database.
- **The marshal console** only lists drops within 90 minutes of their delivery time.
- **Dishes that need a portion or add-on choice** cannot be added yet. That is intended.
- **API schema changed?** Regenerate the client, or CI fails on the up-to-date check.

## Workflow

Branch from `main` (`feat/...`, `fix/...`, `docs/...`), use conventional commits, open a pull
request and wait for CI. No direct commits to `main`. Keep the repository private.
Update `docs/PROGRESS.md` when you finish a task.
