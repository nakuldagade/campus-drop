# Runbook

Operational procedures for Campus Drop by INNOVENTORS. Keep logs payload-free (correlation ID, tool, hashed user, duration, status) while debugging. Never paste tokens, OAuth codes or user data into tickets.

## Swiggy error classes
TODO: map each class to symptom, user impact and action (auth expired, rate limited, terminal `success:false` with HTTP 200, 5xx/timeouts per ADR 0006).

## Refresh-token storm
TODO: symptoms (many `invalid_grant` or lock waits), how the row lock limits it, how to pause refreshes and force re-login.

## LLM provider outage
- Automatic: the router tries `LLM_PROVIDER_ORDER` (default `gemini,groq`) and moves on after a 429, 5xx, timeout (`LLM_TIMEOUT_SECONDS`, 10 s) or empty reply.
- Both down: plan creation degrades to `mode="fallback"` (no LLM) and free-text chat returns 503 `copilot-unavailable` with `fallback: "use_form"`. No action is needed to keep ordering working.
- Switch the primary: set `LLM_PROVIDER_ORDER=groq,gemini` and restart the API.
- Turn the feature off: `COPILOT_ENABLED=false` and restart. The routes then return 404. This is also the production default until a data processing agreement exists (`docs/privacy.md`).

## DB outage
- The app connects through the pooler; migrations and tests use the session or direct connection.
- `GET /api/v1/readyz` reports `database: fail`; `/api/v1/healthz` stays up.
- `GET /api/v1/readyz` shows `copilot.status: degraded`: a configured LLM provider's last call failed and Copilot is on templates. Read the provider's `reason`: `http_404` or `http_400` usually means a retired or wrong model ID, `http_401` or `http_403` a bad key, `http_429` rate limiting, `timeout` or `transport` a network problem. Fix the env var and restart; the status returns to `ok` after the next successful call. `unconfigured` means no provider has both a key and a model.
- After recovery, run `reconcile_placements` once (below) so any order left in `PLACING` is looked up. Never place it again by hand until the Swiggy app has been checked.

## Scheduled drop jobs
Run from `apps/api` with the host scheduler:
- `uv run python manage.py lock_due_rooms` every minute (rooms also lock lazily on read). `--sync` additionally syncs each locked room to its host's Swiggy cart.
- `uv run python manage.py reconcile_placements` every few minutes. It only looks orders up; it never re-sends.

## Token revocation and Fernet rotation
Rotate the vault key with `cd apps/api && uv run python manage.py rotate_fernet` after adding the new key to the Fernet key list (new key first). Requires explicit human approval before touching production secrets. TODO: full step list and revocation of individual users' Swiggy tokens.

## Breach notification
TODO: DPDP steps, who decides, notification contacts and timelines.

## Retention (`purge_expired`)
`manage.py purge_expired` deletes expired OTPs (1 day), idempotency records (expiry), audit events (90 days) and OAuth state rows (1 day). Run it daily; it is idempotent and safe to run more often.

- Local dev or e2e: not scheduled by default. Run once with `cd apps/api && uv run python manage.py purge_expired`, or start the opt-in compose profile that loops every 24 h: `docker compose -f infra/docker-compose.yml --profile ops up purge`.
- Production (container host cron, no extra service needed). Use the platform scheduler with the same api image and command `python manage.py purge_expired`:
  - Render: Cron Job service, schedule `30 21 * * *` (UTC, about 03:00 IST).
  - Railway: a cron service with the same start command and schedule.
  - Fly: `fly machine run <api-image> --schedule daily -- python manage.py purge_expired`.
- Plain host cron example (commented, adapt the compose file path):

```
# 30 21 * * * cd /srv/campus-drop && docker compose -f infra/docker-compose.yml run --rm --no-deps --entrypoint "python manage.py purge_expired" api >> /var/log/purge_expired.log 2>&1
```

Check the output line `purged {...}` in the job logs; alert if the job has not run for 48 h.

## Fest pass signing keys (ADR 0020)
- `FEST_PASS_SIGNING_KEYS=kid:seed,...`: the first entry signs, the rest only verify. Generate with `uv run python manage.py fest_keygen`. Keep a backup outside the server.
- Rotate: put the new line first and keep the old one until the fest is over.
- Loss of every key invalidates issued QR codes; passes are re-signed on the next read after a new key is set.
- Offline scanners cannot see revocations or scans from other devices. Reload the scanner page after rotating a key.

## Duplicate drop windows (the same time listed twice)

Older databases may hold two windows for one start time: one on "Gate 1 pickup" and one on "Fest food court". The code no longer makes new ones. To find and remove the extras (only those with no rooms), in `manage.py shell`:

```python
from django.db.models import Count
from campus.models import DropWindow
dup = DropWindow.objects.values("campus_id", "date", "break_start").annotate(n=Count("id")).filter(n__gt=1)
for d in dup:
    rows = DropWindow.objects.filter(campus_id=d["campus_id"], date=d["date"], break_start=d["break_start"]).order_by("created_at")
    for w in rows[1:]:
        print(w.pickup_point.name, w.date, w.break_start, "rooms:", w.rooms.count())  # review first
        # if rooms == 0: w.delete()
```

Keep the oldest window. If an extra has rooms, move or finish them first; do not delete it.

