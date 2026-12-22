# Campus Drop by INNOVENTORS

![Campus Drop: 5,000 students, one 1-hour break, one gate. One group order per section, on Swiggy MCP.](docs/images/banner.png)

**Order lunch with your section, not alone.** Campus Drop lets students at a college pool their food orders into one
group order timed to their break, pick it up together at one gate, and split the bill automatically. It is built on
[Swiggy's MCP servers](https://mcp.swiggy.com/builders) (Food, Instamart, Dineout and Scenes).

> **A student concept, not an official Swiggy app.** Campus Drop was built by Team INNOVENTORS for the *Swiggy Food
> for Thought Challenge 2.0*. It is not made, endorsed or certified by Swiggy. "Swiggy" and its logo belong to their
> owners; the app shows a "Powered by Swiggy" mark next to anything that comes from Swiggy, as the brand guidelines ask.

**Live demo:** <https://campus-drop-web.vercel.app/>
Sign-in is limited to college email addresses, and the demo talks to the real Swiggy service, so treat it as a
preview. The safest way to try everything is the local setup below, which uses a built-in fake Swiggy server.

---

## The problem

Our campus has about 5,000 students and one 1-hour break per section, at different times. Delivery riders can only
wait at the gates, so every student who orders walks out alone, and a rider makes one trip per order. Delivery fees add
up and the break is gone before lunch arrives.

## What it does

Campus Drop has three parts. Each can be used on its own.

| Part | What it does |
|---|---|
| **Campus Drop** (the core) | A section orders together. Someone opens a **room** for their break, friends join and add dishes, and at the cut-off the host places **one** order. Everyone collects at **one pickup point** with a 4-digit pickup code, and the bill is **split automatically** (cash on delivery or UPI). A gate marshal has a console to hand orders over. |
| **Budget Copilot** (AI) | Plans a week of meals inside a budget and a diet (veg, Jain, high-protein). It reads live menus, suggests swaps and can drop a weekday lunch straight into a Campus Drop room. It **never orders on its own**. |
| **Fest Mode** | For the college fest: free passes with a QR code that can be checked offline, food-court pre-orders on the same drop flow, nearby events from Swiggy Scenes, and Dineout tables after the fest. |

### How one drop works

1. **Open a drop.** Pick your section's break. The room closes for orders 30 minutes before the break.
2. **Add dishes.** Everyone in the room adds items from one restaurant. The cart stays under Swiggy's ₹1,000 limit.
3. **Lock and confirm.** The host sees the exact items and total and confirms. Nothing is ordered before this.
4. **Place.** The server places one Swiggy order, then tracks it.
5. **Collect.** Everyone shows their 4-digit code at the pickup point. The marshal marks each handover.
6. **Split.** Each person's share is computed in whole paise, so the split always adds up to the bill.

## Screenshots

Recorded from the app running against the built-in fake Swiggy server, so no real order was placed.

**Campus Drop: a group order, start to finish**

<table>
  <tr>
    <td align="center"><img src="docs/images/sign-in.png" width="210" alt="Sign-in screen asking for a college email"><br><sub>1. Sign in with a college email, no password</sub></td>
    <td align="center"><img src="docs/images/start-room.png" width="210" alt="Start a room: pick a delivery address and a restaurant"><br><sub>2. Start a room for your break</sub></td>
    <td align="center"><img src="docs/images/room-cart.png" width="210" alt="Room cart with a live cart-limit bar and the menu"><br><sub>3. Friends join and add dishes</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/confirm-order.png" width="210" alt="Review your order: items, fees, total and estimated split"><br><sub>4. The host confirms the exact total</sub></td>
    <td align="center"><img src="docs/images/pickup-code.png" width="210" alt="Order placed with a four-digit pickup code and live tracking"><br><sub>5. One order, one pickup code, live tracking</sub></td>
    <td align="center"><img src="docs/images/bill-split.png" width="210" alt="Automatic bill split between the people in the room"><br><sub>6. The bill splits automatically</sub></td>
  </tr>
</table>

**At the gate, Budget Copilot and Fest Mode**

<table>
  <tr>
    <td align="center"><img src="docs/images/marshal-handover.png" width="210" alt="Marshal console handing over an order by pickup code"><br><sub>Gate marshal hands over by pickup code</sub></td>
    <td align="center"><img src="docs/images/copilot-setup.png" width="210" alt="Budget Copilot form: weekly budget, diet and lunch days"><br><sub>Copilot: set a budget and a diet</sub></td>
    <td align="center"><img src="docs/images/copilot-plan.png" width="210" alt="A week of lunches with swap and cheaper buttons"><br><sub>Copilot: a week of lunches, swap or go cheaper</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/fest-pass.png" width="210" alt="Fest pass with a QR code"><br><sub>Fest Mode: a free pass with a QR code</sub></td>
    <td align="center"><img src="docs/images/dineout-tables.png" width="210" alt="Free Dineout table slots near campus"><br><sub>Fest Mode: book a free Dineout table</sub></td>
    <td></td>
  </tr>
</table>

## Features

**Campus Drop (group ordering)**
- Drops follow each section's own break. Orders close 30 minutes before it starts, and the room shows the cut-off.
- A room has a short code. Friends join with it, add dishes, and see the cart change live.
- Restaurants and menus come live from Swiggy Food, with search and a cart-limit bar (₹1,000 per room, one restaurant).
- Coupons appear only when Swiggy returns them, and a suggested coupon is never shown as applied.
- Before anything is ordered the host sees the exact items, fees, taxes, the total and each person's estimated share.
- Pay with cash on delivery or UPI. Order tracking refreshes about every 10 seconds, with a link to open it in Swiggy.
- A 4-digit pickup code and a **gate marshal console** hand the whole group's order over at once. A wrong code is
  turned away and attempts are counted.
- The bill is split in whole paise, so the shares always add up. Friends mark themselves paid and the host confirms.
  Campus Drop never moves money.

**Budget Copilot (AI planning)**
- Set a weekly budget, a diet (veg, Jain, protein-rich), lunch and dinner days, and cuisines you like or avoid.
- It builds a week of meals from live Swiggy menus. Swap any meal, make a day cheaper, or ask in plain words.
- Diet hints such as "Likely Jain-friendly" and "Protein-rich (estimate)" are labelled as estimates, never as facts.
- Add a planned lunch to a drop room in one tap. The same signed confirmation still applies, so Copilot never
  orders for you.
- The AI model only sees dish names, prices and diet flags. If no model is available the plan falls back to a
  rule-based one instead of failing.

**Fest Mode (campus fest)**
- A free pass with a QR code. It is signed, so a gate can check it offline, and a forged code is rejected.
- Food-court pre-orders on the same drop flow. They are paid to the vendor at pickup and are clearly labelled
  "Not a Swiggy order".
- "Around campus": nearby Swiggy Scenes events, and free Dineout tables booked through Swiggy MCP.

**Everywhere**
- Sign in with a college email and a 6-digit code. No passwords.
- A phone-first layout with a bottom tab bar.
- A "Powered by Swiggy" mark beside every result, cart, confirmation and tracking view, plus a persistent concept label.
- Built-in fake Swiggy server for safe development, and a dev-only panel that lists the Swiggy calls a screen made.

## How it is built

```mermaid
flowchart LR
  B["Browser (React app)"] -->|"/api/v1 only"| A["Django API"]
  A --> S["Swiggy MCP<br/>Food · Instamart · Dineout · Scenes"]
  A --> L["LLMs for Copilot<br/>Gemini, then Groq"]
  A --> D[("Postgres")]
```

The browser only talks to our own API. **Every call to Swiggy, to an AI model and to the database happens on the
server**, so no Swiggy token, AI key or database password ever reaches the browser.

| Layer | Technology |
|---|---|
| Web app | React 19, TypeScript (strict), Vite, Tailwind with shadcn/ui, TanStack Query, Zustand, Framer Motion |
| API | Django 5 with Django Ninja (async), the `mcp` SDK, LangGraph, structlog |
| Database | PostgreSQL (Supabase in production) through the Django ORM |
| AI | Gemini first, Groq as fallback, behind one `LLMProvider` interface |
| Fake Swiggy server | A small Starlette app in `apps/fake-mcp` that imitates the Swiggy tools, so the whole app can be run and tested without touching real orders |

### Safety rules the code enforces

These are rules of the Swiggy platform and of good practice, written into the code, not left to convention:

- **No order, booking or ticket without a signed confirmation.** The server only places an order when it receives a
  token that matches the exact items and total the user saw.
- **Placing an order is never blindly retried.** After an error the server waits, looks the order up, and retries
  only if it definitely does not exist, so nobody is charged twice.
- **Swiggy's limits are enforced:** ₹1,000 cart cap, one restaurant per cart, no scheduled delivery, cash on
  delivery or UPI only (we never ask for a UPI ID), and order tracking no more often than every 10 seconds.
- **Money is whole paise** (integers), shown as ₹ with Indian digit grouping.
- **Privacy by design** (India's DPDP Act): logs hold no personal data, Swiggy data is used only for the user's
  immediate task, analytics is opt-in, and the AI sees only dish names, prices and diet flags.
  See [docs/privacy.md](docs/privacy.md).

## Run it on your own computer

You will need Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24 with [pnpm](https://pnpm.io/), and a
PostgreSQL database (a free Supabase project, or a local Postgres with `DB_SSLMODE=disable`).

```bash
git clone https://github.com/nakuldagade/campus-drop.git
cd campus-drop
pnpm install
cp .env.example .env     # fill in your own values; never commit this file
```

Set up the database once:

```bash
cd apps/api
uv sync
DB_USE_DIRECT=1 uv run python manage.py migrate
uv run python manage.py seed_demo
```

Then start three things, each in its own terminal, from the repository root:

```bash
cd apps/fake-mcp && uv run python server.py
```

```bash
cd apps/api && uv run python manage.py runserver 8000
```

```bash
pnpm -C apps/web dev
```

Open <http://localhost:5173>. Keep `MCP_MODE=fake` in `.env`: the app then talks to the built-in fake server, so
nothing real is ordered. To sign in, use a demo account such as `student1@example.edu` (up to `student6`, plus
`marshal1` and `marshal2` for the gate-marshal console). The sign-in code is printed in the API terminal.

More detail, and the traps people run into, is in [CONTRIBUTING.md](CONTRIBUTING.md).

### Run the tests

```bash
cd apps/api && uv run pytest -q          # API
pnpm -C apps/web test --run              # web unit tests
pnpm -C apps/web e2e                     # browser journeys (Playwright)
cd apps/fake-mcp && uv run pytest -q     # fake Swiggy server
```

Tests always run against the fake server. Real order, payment and booking calls are made only by a human.

## Project status

The three parts are built and have been run end to end against the fake Swiggy server, including cash and UPI
orders, the marshal handover, Copilot plans and the Fest flows, plus the failure paths (changed cart, a payment
that never completes, a duplicate "place" tap).

**Not yet done:** a real order against live Swiggy. That needs a person to sign in to Swiggy and place the order
(by design, no automated test may), so it has not been run. Live Dineout and Scenes fields are also unverified.
The honest, dated record is in [docs/PROGRESS.md](docs/PROGRESS.md).

## What's next

- **One real order against live Swiggy**, placed by a person, to confirm the last unknowns. The steps are in
  [docs/LIVE-PASS.md](docs/LIVE-PASS.md).
- **Things that need Swiggy's side.** Campus Drop builds the screens and labels them in the app, but does not fake
  them. The full list is in [docs/swiggy-dependencies.md](docs/swiggy-dependencies.md). The main ones are:
  - batching several orders into one rider trip to a campus gate, and a rider handover at the gate
  - cancelling an order through MCP, and push updates instead of polling
  - the campus canteen and fest stalls listed on Swiggy, and the fest listed on Swiggy Scenes
  - structured diet data (Jain, protein) instead of our keyword estimates
- **Dish options.** Dishes that need a portion or add-on choice cannot be added yet.
- **A license**, if the code is to be reused.

## Repository map

| Path | What is in it |
|---|---|
| `apps/web` | The React app. One folder per feature under `src/features` (drop, copilot, fest, marshal, and so on) |
| `apps/api` | The Django API: `campus` (sections, drop windows), `drop` (rooms, orders, split), `copilot`, `fest`, `swiggy` (OAuth and MCP client) |
| `apps/fake-mcp` | The fake Swiggy server used for development and tests |
| `packages/api-client` | The TypeScript client generated from the API's OpenAPI schema |
| `infra` | Dockerfiles and a Docker Compose file |
| `docs` | Decisions, API notes, privacy, runbook and deployment guides (below) |

## Documentation

| Read this | To learn |
|---|---|
| [docs/PROGRESS.md](docs/PROGRESS.md) | What is built, what was verified, and what is still open |
| [docs/adr/](docs/adr) | Why each major decision was made (24 short records) |
| [docs/api.md](docs/api.md) | The API reference |
| [docs/privacy.md](docs/privacy.md) | What data is stored, why, and for how long |
| [docs/swiggy-dependencies.md](docs/swiggy-dependencies.md) | What we need from Swiggy and cannot fake |
| [docs/DEMO.md](docs/DEMO.md) | The script for the 3-minute demo video |
| [docs/DEPLOY.md](docs/DEPLOY.md), [docs/DEPLOY-VERCEL.md](docs/DEPLOY-VERCEL.md) | Hosting on Render and Vercel, or all on Vercel |
| [docs/LIVE-PASS.md](docs/LIVE-PASS.md) | How a human runs one real order against live Swiggy |
| [docs/BUILD-KIT.md](docs/BUILD-KIT.md) | How the repository was set up for building with Claude Code |

## Team

Team **INNOVENTORS**: B.Tech students at SVKM's Dwarkadas J. Sanghvi College of Engineering, Mumbai.

## License

No open-source license has been chosen yet, so by default all rights are reserved. Ask before reusing the code.
