#!/usr/bin/env bash
# Run the API against a LOCAL Postgres and the FAKE Swiggy MCP, without touching .env.
# Real environment variables win over .env, so this overrides only what it must.
# One-time setup:  brew install postgresql@16 && brew services start postgresql@16 && createdb campusdrop
#                  then migrate and seed (see the bottom of this file).
set -euo pipefail

export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/apps/api"

LOCAL_DB="postgres://$(whoami)@localhost:5432/campusdrop"
export DATABASE_URL="$LOCAL_DB" DIRECT_DATABASE_URL="$LOCAL_DB" TEST_DATABASE_URL="$LOCAL_DB"
export DB_SSLMODE=disable
export MCP_MODE=fake SWIGGY_MCP_BASE=http://localhost:8765
export EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
# Current model IDs (the old defaults are retired and make Copilot fall back to templates).
export GEMINI_MODEL="${GEMINI_MODEL:-gemini-3.1-flash-lite}" GROQ_MODEL="${GROQ_MODEL:-openai/gpt-oss-20b}"

# Fest pass signing key: created once, kept outside the repo so passes stay valid across restarts.
KEYFILE="$HOME/.campus-drop-fest-key"
[ -f "$KEYFILE" ] || uv run python manage.py fest_keygen | tail -1 > "$KEYFILE"
export FEST_PASS_SIGNING_KEYS="$(cat "$KEYFILE")"

PORT="${1:-8000}"
exec uv run python manage.py runserver "$PORT"

# Migrate and seed (once):
#   DB_USE_DIRECT=1 uv run python manage.py migrate && uv run python manage.py seed_demo
