# ADR 0003: Supabase connections (pooler vs direct) and the test database on Supabase

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
Supabase Postgres is our only database. We use it through the Django ORM, and the browser never connects to it. The team decided on 15 Dec:
- Supabase is used from day one, with no local Postgres container.
- **pytest also runs on Supabase**, over the direct connection.

Supabase's current docs (checked 15 Dec 2026, "Connecting to Postgres") list three ways to connect:

| Method | Host:port | Network | Notes |
|---|---|---|---|
| Direct | `db.<ref>.supabase.co:5432` | **IPv6 only** on Free/Pro unless the IPv4 add-on is bought | Recommended for persistent backends and migrations |
| Shared pooler, session mode | `aws-<n>-<region>.pooler.supabase.com:5432` | IPv4 | Supports prepared statements. A drop-in replacement for direct on IPv4-only networks |
| Shared pooler, transaction mode | same host `:6543` | IPv4 | **No prepared statements**, no cursors that outlive a transaction, no session state (`SET`, `LISTEN`, temp tables) |

## Decision

### Runtime (`DATABASE_URL`)
- The shared pooler in **transaction mode** (`:6543`), so the same settings work on serverless and container hosts.
- `DATABASES["default"]` is parsed from `DATABASE_URL` by django-environ with:
  - `ENGINE = django.db.backends.postgresql` (psycopg 3)
  - `DISABLE_SERVER_SIDE_CURSORS = True`
  - `OPTIONS = {"prepare_threshold": None, "sslmode": "require"}`
  - `CONN_MAX_AGE` from env: 0 on serverless, 60 on container hosts and locally. Health checks are on (`CONN_HEALTH_CHECKS = True`).
  - No Django-side connection pool (`OPTIONS["pool"]` unset): Supavisor is the pool.
- Code must not rely on session state: no `SET` outside a transaction, no advisory locks held across transactions, no `LISTEN/NOTIFY`. `select_for_update` inside `transaction.atomic()` is fine.

### Migrations (`DIRECT_DATABASE_URL`)
- Migrations run on the **direct** connection, or on **session mode** `:5432` if the machine has no IPv6.
- Selection uses an env switch, not a second DB alias: `DB_USE_DIRECT=1 uv run python manage.py migrate` makes `default` read `DIRECT_DATABASE_URL`.
  - One alias avoids pytest-django creating a test database per alias and avoids router complexity.
- One migration enables **RLS with no policies** on every table we create, plus Django's tables (defence in depth; the `anon` and `authenticated` roles can read nothing).

### Tests (`TEST_DATABASE_URL`)
- `config.settings.test` reads `TEST_DATABASE_URL`. This is a direct connection to a Supabase project, or session mode as the IPv4 fallback. It never uses the transaction pooler, because test DB creation and teardown need a session.
- **Unique test DB name per run**: `TEST["NAME"] = f"test_campusdrop_{TEST_RUN_ID}"`.
  - CI sets `TEST_RUN_ID=${{ github.run_id }}_${{ github.run_attempt }}`.
  - Locally the default is a random 8-hex suffix.
  - With pytest-xdist, pytest-django appends the worker suffix itself.
- `MCP_MODE=fake` is forced in test settings (CLAUDE.md rule 9).
- **CI (team decision, 15 Dec): GitHub Actions uses a Postgres 16 service container**, not Supabase. CI sets `TEST_DATABASE_URL` to that service. Local test runs stay on Supabase. The code path is identical; only the URL differs.
- A `scripts/drop_stale_test_dbs.py` job drops `test_campusdrop_*` databases older than 24 h, to clean up after aborted runs.
- This supersedes two lines in the kit's skills: "Postgres service" for `test-api` in `testing-qa`, and the "Postgres 16 container" for local dev in `supabase-postgres`. Those skills should be updated.

## Alternatives
- **Local Postgres 16 container for dev and CI (the kit default).** Faster, offline and isolated. Not chosen by the team, which wants parity with Supabase from day one. It stays the documented fallback for CI.
- **Session mode for runtime.** Prepared statements would work, but it is limited by pool size per project and is worse on serverless. Transaction mode suits every host we are considering (ADR 0008).
- **Two DB aliases (`default` and `direct`) with a router.** Rejected: pytest-django would provision test DBs for both, and routing mistakes are easy.
- **Transactional rollback only (`--reuse-db` on a shared DB).** Rejected: parallel runs and developers would collide.

## Consequences and risks
- **IPv6 reachability.** The direct host is IPv6-only on the Free and Pro plans. Home ISPs, some Windows setups and **GitHub-hosted runners (reported to lack IPv6; to confirm)** may not reach it. In that case `DIRECT_DATABASE_URL` and `TEST_DATABASE_URL` use the **session pooler** `:5432`, or the team buys the IPv4 add-on.
- **To confirm against live Supabase:** that the pooler user (`postgres.<ref>`) can `CREATE DATABASE` through session mode and then connect to the new `test_*` database through Supavisor. If not, local tests also move to a Postgres container (CI already uses one).
- Tests need network access and are slower (round trips to the Supabase region). Keep the suite DB-light; mark slow integration tests.
- **Measured 15 Dec:** the M0 backend suite (121 tests, core + campus) took 11 min 20 s on Supabase (~5.6 s per test). The team was offered a local Docker Postgres for tests only and **chose to keep Supabase** (15 Dec). Consequences: the Stop quality-gate hook's 540 s pytest timeout will be exceeded and that step then reports "skipped" rather than failing, so a full `uv run pytest -q` must be run explicitly before closing a task; `--reuse-db` with a fixed `TEST_RUN_ID` is the documented way to iterate faster.
- **Shared project (team decision, 15 Dec): tests use the same Supabase project as dev**, via the session pooler (`TEST_DATABASE_URL` = same string as `DIRECT_DATABASE_URL`). Accepted risks: leftover `test_campusdrop_*` databases eat the free 500 MB (mitigated by `drop_stale_test_dbs.py`), and test runs share the free-plan connection limit with the running app (avoid running tests during a demo). Test databases never use the name `postgres`, and settings refuse a test DB name not starting with `test_`.
- Supabase Free projects pause when inactive and have connection limits. CI may fail when a project is paused; the runbook covers resuming it.
- The transaction pooler forbids long-lived session features. That rules out `LISTEN/NOTIFY` for live updates, which is consistent with ADR 0007 (polling).
- Rate-limit cache rows (ADR 0002) and sessions add DB writes. That is acceptable at pilot scale.
