# Runbook

Operational procedures for Campus Drop by INNOVENTORS. Keep logs payload-free (correlation ID, tool, hashed user, duration, status) while debugging. Never paste tokens, OAuth codes or user data into tickets.

## Swiggy error classes
TODO: map each class to symptom, user impact and action (auth expired, rate limited, terminal `success:false` with HTTP 200, 5xx/timeouts per ADR 0006).

## Refresh-token storm
TODO: symptoms (many `invalid_grant` or lock waits), how the row lock limits it, how to pause refreshes and force re-login.

## LLM provider outage
TODO: Gemini then Groq fallback behind `LLMProvider`; how to switch the primary via env and degrade the Budget Copilot.

## DB outage
TODO: app runs on the pooler, migrations on the direct/session connection; readiness (`/api/v1/readyz`) behaviour and recovery steps.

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
