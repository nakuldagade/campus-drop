#!/usr/bin/env bash
# Prints fresh production secrets as KEY=value lines. Run it yourself, in your own terminal, and paste
# the values into the Render dashboard. Nothing is written to disk, and these must never be committed.
# Use new values for production: never reuse the ones from your local .env.
#
#   ./scripts/gen-prod-secrets.sh
set -euo pipefail
cd "$(dirname "$0")/../apps/api"

tok() { uv run python -c "import secrets; print(secrets.token_urlsafe(48))"; }

echo "DJANGO_SECRET_KEY=$(tok)"
echo "HASH_PEPPER=$(tok)"
echo "CONFIRMATION_TOKEN_SECRET=$(tok)"
echo "FERNET_KEYS=$(uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")"
# fest_keygen prints the kid:seed entry on its last line (see docs/runbook.md).
echo "FEST_PASS_SIGNING_KEYS=$(DJANGO_SETTINGS_MODULE=config.settings.dev uv run python manage.py fest_keygen | tail -1)"
echo
echo "Keep a private copy of FERNET_KEYS and FEST_PASS_SIGNING_KEYS: losing them locks stored tokens and invalidates passes." >&2
