# ADR 0013: Drop windows and the cut-off lock without a job runner

- Status: Accepted
- Date: 2026-12-16
- Milestone: M1

## Context
BUILD_PROMPT §6.2:
- For each distinct break start time today, create a drop.
- The delivery target is break start + 5 min.
- The cut-off is 35 min before the target.
- Sections that share a break share the drop.
- Admin can merge neighbouring windows.
- At cut-off, the room locks automatically.

Swiggy has no scheduled delivery, so timing is ours. Placement happens when the host confirms.

Hosting constraints:
- We run on localhost for the demo and on a container or serverless host later.
- There is no Celery or Redis.
- The Supabase transaction pooler forbids LISTEN/NOTIFY (ADR 0003, 0007).

## Decision

### Windows
1. `campus/services/drops.py::ensure_windows(campus, date)` is idempotent.
   - For every active section's `BreakSlot` on `date.weekday()`, it groups by `start_time`.
   - It runs `get_or_create` on `DropWindow(campus, pickup_point=campus's active pickup point, date, break_start)` with:
     - `delivery_target = aware(date, break_start, campus.tz) + DROP_DELIVERY_OFFSET_MIN` (5);
     - `cutoff_at = delivery_target − DROP_CUTOFF_LEAD_MIN` (35).
   - It adds the sections to the M2M.
   - It is called by `GET campus/today`, `POST rooms`, Copilot schedule-lunch, `seed_demo`, and the command `generate_drops --days N`.
2. **Merge:**
   - **Admin action** "Merge selected windows" (same campus, pickup point and date; neighbouring starts within 30 min). The earliest window becomes the target.
     - Its `delivery_target` becomes `max(break_start) + 5 min` and its `cutoff_at` becomes `delivery_target − 35 min`.
     - The others get `merged_into = target`.
     - Their sections and DRAFT rooms move to the target in one transaction.
     - The action is refused if any involved window is past its cut-off, or if any room is past DRAFT.
   - **Auto-merge:** `Campus.auto_merge_gap_minutes` (default 0, off). `ensure_windows` merges new windows whose starts differ by at most the gap, using the same rule.
   - Lookups always follow `merged_into`, one level only, because merging into a merged window is refused.
3. **Phase** is computed, not stored: `open | locked | delivering | closed | cancelled` (contract §3). Only admin cancellation is stored.

### Cut-off lock (lazy and command)
1. **Lazy lock on access:**
   - `drop/services/cutoff.py::lock_if_due(room)` runs at the start of every room read or write: state, get, lines, join, lock, sync and confirmation.
   - If `room.status == DRAFT` and `now >= drop.cutoff_at`, it calls `transition(→ LOCKED, actor=system)`.
   - The check is a timestamp compare on already-loaded rows. The transaction happens only when due.
   - Lazy lock **never** calls Swiggy.
2. **Command:** `manage.py lock_due_rooms [--sync]` locks all DRAFT rooms with `cutoff_at <= now`, using `select_for_update(skip_locked=True)` in batches of 50.
   - With `--sync`, it also performs the host-cart sync (ADR 0015) using the host's connection. This is allowed because the host acknowledged the replacement when creating the room. Sync failures leave the room LOCKED and are audited.
   - The production cron runs every minute, through the host scheduler or a GitHub Actions cron calling the command in the container.
   - Locally the command is optional: the host's client auto-syncs.
3. **Host client behaviour:** when the host's room poll shows LOCKED with `synced_cart == null`, the client calls `POST rooms/{code}/sync` once, with the stored acknowledgement, and shows progress. Members see "Locked. Your host is finalising the order."
4. **Early lock:** the host may lock before cut-off (`POST rooms/{code}/lock`). There is no unlock endpoint in M1. To change items, the host reduces lines (→ LOCKED) or cancels.
5. **Late placement** is warned, not blocked. If `now + 30 min > delivery_target`, the confirmation summary sets `late_warning=true` with copy "This may arrive after your break starts."

## Alternatives
- **Celery beat or django-q.** Rejected: new dependencies and infrastructure, and the 22 Dec demo is localhost.
- **Postgres `pg_cron` on Supabase.** Rejected: it puts business logic in the DB and cannot call Swiggy.
- **Lock only by command.** Rejected: rooms would stay editable past cut-off whenever cron is late or absent, as in local dev.
- **Store the phase on DropWindow.** Rejected: it is derived from time, and storing it invites drift.
- **Merge target = earliest start.** Rejected: food would arrive before the later section's break. Using the latest start + 5 min keeps everyone's food inside their break, given 1-hour breaks.

## Consequences
- The freezegun tests cover:
  - shared breaks sharing a window;
  - the exact cut-off boundary (`>=`);
  - lazy lock on `state`;
  - command idempotency;
  - merge maths and the refusal rules;
  - timezone correctness (IST campus, UTC storage).
- Playwright uses the host's early lock instead of waiting for cut-off.
- Without cron in production, rooms still lock as soon as anyone looks at them. Only the unattended sync depends on cron.

## Amendment, 2026-12-19: more than one active pickup point

The Fest seed adds a second active pickup point ("Fest food court") to the same campus. Choosing "the" active point by name picked it over "Gate 1 pickup", and because the unique key includes the pickup point, `ensure_windows` made a second window for every start time. The Monday list showed each time twice.

- **The drop point is the campus's oldest active pickup point** (`created_at`, then name). Later points, such as vendor points, never take over drop windows.
- **There is one window per distinct break start, whatever the point.** `ensure_windows` reuses an existing window for that start before creating one.
- Existing duplicate rows are not deleted by code. Clean them up by hand (see `docs/runbook.md`).

