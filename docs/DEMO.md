# Demo video: 3-minute script

The video is 30% of the score and is judged on **Swiggy MCP usage** and feasibility. So every
scene shows two things at once: what the student sees, and the Swiggy MCP tool call that tap
triggers. Target length is 3:00. Hard limit is whatever the challenge sets, so cut, don't speed up.

## Be honest about fake versus live

Everything below runs against the **fake Swiggy MCP** (`MCP_MODE=fake`, port 8765), which mirrors the
live tool shapes. The live Swiggy servers need a human OAuth login, and CLAUDE.md makes live order,
payment and booking calls human-only.

- Put a caption on any fake-backed footage: **"Recorded against a Swiggy MCP test double"**.
- A real segment is far stronger for "Swiggy MCP usage". Record scene 1's place-order step yourself
  against live Swiggy (your own account, a small COD cart you are happy to receive or cancel), and
  show the live `place_food_order` line in the tool-call view. Nobody else can do this step for you.
- Never present fake output as live, and never claim the app is official. The concept label stays
  visible in the app shell. Rider batching is a roadmap item that needs Swiggy dispatch
  integration, so say "would", not "does".

## Pre-flight checklist (do this every take)

1. **Local database, fake MCP, web.** Three terminals:

   ```bash
   cd apps/fake-mcp && uv run python server.py
   ./scripts/dev-api-local.sh
   pnpm -C apps/web dev
   ```

   The local-database script matters: the remote Supabase adds seconds to every tap, which reads as
   a broken app on video.
2. **An open drop.** A drop only takes orders until 30 minutes before the break. Add one about 90
   minutes ahead for all demo sections (it refuses to run too close to midnight):

   ```bash
   cd apps/api && DATABASE_URL=postgres://$(whoami)@localhost:5432/campusdrop DB_SSLMODE=disable \
     uv run python manage.py shell -c "
   import datetime as dt
   from django.utils import timezone
   from campus.models import BreakSlot, Section
   from campus.services import drops
   now = timezone.localtime(timezone.now(), drops.campus_tz(Section.objects.first().campus))
   start = (now + dt.timedelta(minutes=90)).replace(second=0, microsecond=0)
   start = start.replace(minute=(start.minute // 15) * 15)
   if start.date() != now.date():
       raise SystemExit('Too close to midnight: record tomorrow or on a weekday.')
   for s in Section.objects.filter(code__startswith='DEMO'):
       BreakSlot.objects.get_or_create(section=s, weekday=now.weekday(), start_time=start.time(),
                                       defaults={'end_time': (start + dt.timedelta(minutes=45)).time()})
   print('break', start.strftime('%H:%M'), 'orders close', (start - dt.timedelta(minutes=30)).strftime('%H:%M'))
   "
   ```

   Record before the printed "orders close" time. On a weekday the seeded drops already work.
3. **Fresh state.** Delete leftover rooms between takes (demo users only):

   ```bash
   cd apps/api && DATABASE_URL=postgres://$(whoami)@localhost:5432/campusdrop DB_SSLMODE=disable \
     uv run python manage.py shell -c "
   from drop.models import GroupRoom
   print(GroupRoom.objects.filter(host__email__endswith='@example.edu').delete()[0], 'rows')"
   ```

4. **Two browser windows**, signed in as `student1@example.edu` (host) and `student2@example.edu`
   (friend). The sign-in code prints in the API terminal. Both connect Swiggy once on **Profile**
   (instant in fake mode). Sign in `marshal1@example.edu` in a third window for scene 2.
5. **Tool-call view (optional, off by default).** The panel is hidden unless you start the web app
   with `VITE_SHOW_CALL_PANEL=true pnpm -C apps/web dev` (dev build only). Plain
   `pnpm -C apps/web dev` shows no panel, which is the way to record scenes without it. With the
   switch on, a **Swiggy calls** panel appears at the bottom right once you are signed in. Open it
   once; it stays open across reloads. Every call the backend makes for the signed-in user appears
   within about 1.5 s: time, server, tool, duration, tries and a green or red mark. It never shows arguments or results. Its header says "Swiggy MCP test
   double" in fake mode and "live Swiggy" in live mode. Use **Clear** between takes.

   The API must run in DEBUG (the default dev settings and `scripts/dev-api-local.sh` both do).
   In production the panel and its endpoint do not exist. Each browser window shows only its own
   user's calls, so the host window shows the host's, and the friend window the friend's.

   Backup if the panel misbehaves: filter the API terminal to one line per call, never payloads:

   ```bash
   ./scripts/dev-api-local.sh 2>&1 | python3 -u -c "
   import sys, json
   for l in sys.stdin:
       try: d = json.loads(l)
       except ValueError: continue
       if d.get('event') == 'swiggy.mcp_call':
           print(f\"{d['server']:8} {d['tool']:22} {d['status']:5} {d['duration_ms']:>5} ms\", flush=True)"
   ```

6. **Hide secrets.** Never show `.env`, a shell with keys exported, or the Supabase dashboard.
   Browser at 110% zoom, notifications off, window about 390 px wide for the phone feel.

## Timeline

| Time | Scene | On screen | Swiggy MCP calls visible |
|---|---|---|---|
| 0:00 to 0:15 | The problem | Slide or B-roll: 5,000 students, one 1-hour break, riders stopped at gate 1 | none |
| 0:15 to 1:40 | 1. Campus Drop: group order | Host starts a room, a friend joins, sync, confirm, place, split | `get_addresses`, `search_restaurants`, `get_restaurant_menu`, `flush_food_cart`, `update_food_cart`, `get_food_cart`, `fetch_food_coupons`, `get_payment_options`, `place_food_order`, then `track_food_order` every ~10 s |
| 1:40 to 2:00 | 2. Gate handover | Marshal enters the 4-digit code | none (our own handover, no Swiggy call) |
| 2:00 to 2:25 | 3. Budget Copilot | Plan a week, swap a meal, schedule a lunch into a drop | `search_restaurants`, `search_menu`, `get_restaurant_menu` |
| 2:25 to 2:45 | 4. Fest Mode | Pass QR, food-court pre-order, a free Dineout table | `discover_events`, `search_restaurants_dineout`, `get_available_slots`, `book_table` (the food court makes no Swiggy call) |
| 2:45 to 3:00 | Close | Architecture line, "Powered by Swiggy", concept label | none |

### Scene 1: Campus Drop (0:15 to 1:40)

| Beat | Do | Say |
|---|---|---|
| 0:15 | Host, **Drop** tab. Point at the open drop and its cut-off. | "Each section's break is a drop. Orders close 30 minutes before." |
| 0:25 | **Start a room**, pick the **WORK** address (Near Gate 1), search "thali" and tap the restaurant, tick the cart-replace box, **Create room**. | "Restaurants and menus come live from Swiggy Food over MCP." (`search_restaurants`, `get_restaurant_menu`) |
| 0:40 | Host adds one item. Friend window: open the invite link, tap **Join room**, add two items. | "A friend joins with a code and adds their own items." |
| 0:55 | Host: **Lock room** (confirm the "Lock this room?" dialog), then **Review and pay**. On Checkout tick the box and tap **Sync cart**. | "On lock we build one Swiggy cart from everyone's items." (`flush_food_cart`, `update_food_cart`, `get_food_cart`) |
| 1:05 | Show the fee lines, step 2 and the coupon line (a coupon is only suggested, never auto-applied), keep **COD**. **Review order**. | "The host sees the exact items and total before anything is ordered." |
| 1:15 | In the confirm sheet, **Place order (cash on delivery)**. The sheet expires 5 minutes after it opens, so do not pause on it. | "Nothing is placed without this signed confirmation. Then a single `place_food_order`." |
| 1:25 | Order page: pickup code and the **Split** card with two lines. Friend taps **I've paid the host**, host taps **Confirm received** on the friend's line. The panel fills with `track_food_order` rows here, so tap **Clear** first. | "The bill splits automatically and the pickup code is for the gate." |

Show the **Powered by Swiggy** badge on the results, the cart and the order page. Do not narrate
fees as a pooling saving: fees are Swiggy's, and the app only splits them.

### Scene 2: Gate handover (1:40 to 2:00)

Marshal window, **/marshal**. Type a wrong code such as 1234 once (rejected: "No active order
matches that code. 9 attempts left."), then **C** and the order's pickup code (shown on the order
page, and the same for every member of the room). The queue then reads "1 handed over". Say: "One rider drop at gate 1 instead of many
walks out of campus."

### Scene 3: Budget Copilot (2:00 to 2:25)

**Copilot** tab, set a weekly budget and a diet (veg), pick the campus address, tap **Build my
week**, then use **Ask the Copilot** to swap a dish (the **Swap** and **Cheaper** buttons on each
day also work without the model). Tap **Add Monday lunch to my drop**; the dialog asks you to
confirm, then to tick the cart-replace box and tap **Create room and add** ("Added to your Monday
drop room"). Say: "The
model only sees item names, prices and diet flags. It never places an order; the same confirmation
step applies."

Before recording, confirm `/readyz` shows `copilot.status: ok`. If it shows `degraded` with
`http_404`, the model IDs in `.env` are retired and the plan will silently be the template
fallback. Use `gemini-3.1-flash-lite` and `openai/gpt-oss-20b`.

### Scene 4: Fest Mode (2:25 to 2:45)

**Fest** tab: **Register for a free pass**, then **View your QR pass**. **Food court**: add an
item, pick a slot, **Review pre-order**, **Place pre-order** (say it is not a Swiggy order: the
vendor is paid at pickup, so no Swiggy call appears). **Around campus**: it opens on Events, so
tap **Tables**, search a dish, **Find tables**, pick a restaurant, **Book**, **Confirm booking**
(free, nothing to pay; the review expires in a few minutes). Do **not** open the gate scanner. The seeded fest is in March 2027,
so a real scan answers "not yet valid" today.

### Close (2:45 to 3:00)

Show the architecture in one sentence: "Browser to our backend to Swiggy MCP; no tokens, keys or
Swiggy URLs ever reach the browser." Finish on the **Powered by Swiggy** badge with the concept
label visible.

## Gaps to fix or work around

- **The call panel is dev-only, opt-in and per user.** It is the on-screen proof of "Swiggy MCP
  usage", but it is hidden unless `VITE_SHOW_CALL_PANEL=true` and it is not in the production
  build, so record the video from `pnpm dev`, not a deployed site.
  Crop or hide the dev-only label if it distracts; do not claim it is a product feature.
- **Live Swiggy is unrecorded.** See "Be honest about fake versus live".
- **Fest check-in** cannot succeed before March 2027.
- **Instamart** is provisional (no live schema yet). Leave it out of the video.
- **Dry-run result (2026-12-20, fake MCP, empty LLM keys).** Every beat above was walked in a
  browser and the wording now matches the app. Not covered: the model path (Copilot built its plan
  in template mode and chat said "unavailable", so check `/readyz` and a real plan before
  recording) and timing (nothing was timed). Scene 1 alone is about 25 taps, so open the room
  with both windows already signed in.
- **Rehearse once for time.** 3:00 is tight for scene 1. If it runs long, drop the coupon line and
  the second friend item first.
