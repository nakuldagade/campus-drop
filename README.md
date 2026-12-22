# Campus Drop by INNOVENTORS

**Order lunch with your section, not alone.** Campus Drop lets students at a college pool their food orders into one
group order timed to their break, pick it up together at one gate, and split the bill automatically. It is built on
[Swiggy's MCP servers](https://mcp.swiggy.com/builders) (Food, Instamart, Dineout and Scenes).

> **A student concept, not an official Swiggy app.** Campus Drop was built by Team INNOVENTORS for the *Swiggy Food
> for Thought Challenge 2.0*. It is not made, endorsed or certified by Swiggy. "Swiggy" and its logo belong to their
> owners; the app shows a "Powered by Swiggy" mark next to anything that comes from Swiggy, as the brand guidelines ask.

**Live demo:** <https://campus-drop-kohl.vercel.app>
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
