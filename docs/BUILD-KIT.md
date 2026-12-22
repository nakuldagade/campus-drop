# The Claude Code build kit

This page describes how the repository was set up so Claude Code could build Campus Drop. It is background for
maintainers, not an introduction to the product: for that, read the [README](../README.md). Paths below are
relative to the repository root. Working on the code? Start with [CONTRIBUTING.md](../CONTRIBUTING.md).

This kit sets up a repository so Claude Code can build Campus Drop by INNOVENTORS (pitched to Swiggy as the "Swiggy Campus" concept) as a shipping-quality product: Campus Drop, Budget Copilot and Fest Mode on Swiggy MCP. Every Swiggy, LLM and database call runs on the backend.

## What's inside

| Path | Purpose |
|---|---|
| `BUILD_PROMPT.md` | The master prompt you paste into Claude Code. Covers spec, architecture, acceptance criteria and milestones. |
| `CLAUDE.md` | Project memory that Claude Code loads automatically: the golden rules, stack, commands and conventions. |
| `.claude/skills/` | 9 project skills: `swiggy-mcp-integration`, `swiggy-brand-ui`, `django-ninja-api`, `supabase-postgres`, `copilot-llm`, `dpdp-compliance`, `testing-qa`, `ship-check` (`/ship-check`) and `new-mcp-tool` (`/new-mcp-tool`). |
| `.claude/agents/` | 11 subagents: architect, mcp-integration-engineer, backend-engineer, frontend-engineer, copilot-ai-engineer, qa-engineer, design-reviewer, security-privacy-reviewer, code-reviewer, devops-release and docs-writer. |
| `.claude/settings.json` | Hooks and permissions (see below). |
| `.claude/hooks/*.py` | Hook scripts, using only the Python standard library. |
| `.mcp.json` | Optional: connects **Claude Code itself** to Swiggy MCP so it can read live tool schemas while developing. A hook blocks every order, payment and booking tool. |
| `.env.example` | Every environment variable the app needs. Copy it to `.env` and fill it in locally. Never commit `.env`. |
| `docs/` | Starter `PROGRESS.md` and `swiggy-dependencies.md` (for the deck's Execution slide). |

## Hooks

| Event | Script | What it does |
|---|---|---|
| SessionStart | `session_start.py` | Gives Claude the branch, uncommitted changes, PROGRESS.md and the golden rules |
| PreToolUse (Bash) | `guard_bash.py` | Blocks force-push and pushes to main, staging or printing `.env`, echoing secrets, curl to live Swiggy with a token, and shell-invoked order or booking tools. Asks first before prod deploys, DB wipes and `MCP_MODE=live`. |
| PreToolUse (Edit/Write) | `guard_edits.py` | Blocks writing `.env` files and hard-coded keys, JWTs or DB passwords. Under `apps/web`, also blocks any reference to `mcp.swiggy.com`, Supabase clients, LLM SDKs, tokens or secret `VITE_*` vars. This is how the backend-only rule is enforced. |
| PreToolUse (`mcp__swiggy.*`) | `block_live_orders.py` | When Claude Code is connected to live Swiggy MCP, denies placement, payment and booking tools and asks before cart or address changes |
| PostToolUse (Edit/Write) | `format_on_edit.py` | Runs ruff (Python) or Prettier and ESLint (TS) on the edited file. Never blocks. |
| Stop | `quality_gate.py` | Before Claude finishes, runs lint, types and fast tests for whichever app changed. If anything fails, Claude keeps fixing. It has a loop guard. |

## How to use it

1. Create a **private** GitHub repo and copy this kit's contents into its root, keeping the dot-folders.
2. Install the prerequisites: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+, pnpm, Docker, and Claude Code.
3. Copy `.env.example` to `.env`. Fill in the Supabase connection strings, the Gemini and Groq keys and generated secrets. Leave `MCP_MODE=fake` until M1 is green.
4. Open the repo in Claude Code and switch to **plan mode**. Paste the whole of `BUILD_PROMPT.md`.
5. Review and approve the M0 plan. After each milestone, check the `/ship-check` report and `docs/PROGRESS.md` before saying "continue".
6. Optional: run `/mcp` in Claude Code to sign in to the Swiggy servers from `.mcp.json` (phone + OTP), so Claude can read live tool schemas.

**Windows:** if `python3` isn't on PATH, change `python3` to `py` in `.claude/settings.json`.

## Before the live demo
- A human places the one real COD order (under ₹1,000) through the app UI, for example your own lunch. Claude Code is blocked from doing it.
- Hosted redirect URIs (for example on Vercel) must be HTTPS and registered by emailing builders@swiggy.in. Localhost needs no approval.
- Production traffic needs Swiggy production access, granted after 48 hours of green staging. Production use of Gemini or Groq, which run outside India, also needs a data agreement with Swiggy (see `docs/privacy.md` once it's generated).
- Keep the repo and the demo private. The challenge forbids public posting without Swiggy's approval.
