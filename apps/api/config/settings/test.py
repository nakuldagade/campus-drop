"""Test settings (ADR 0003).

Tests use TEST_DATABASE_URL (direct or session connection, never the transaction pooler) and a
unique test database per run. MCP_MODE is forced to fake (CLAUDE.md rule 9).
"""

import secrets

from django.core.exceptions import ImproperlyConfigured

from .base import *
from .base import build_database, env

DEBUG = False
SECRET_KEY = "test-only-secret-key-not-for-any-real-use"  # noqa: S105
MCP_MODE = "fake"
TRUSTED_PROXY_COUNT = 0
SWIGGY_MCP_BASE = "http://localhost:8765"
COLLEGE_EMAIL_DOMAINS = ["svkmmumbai.onmicrosoft.com"]  # pinned: tests never depend on .env
FERNET_KEYS = env.list("FERNET_KEYS", default=[])
HASH_PEPPER = "test-pepper"
# Throwaway key, fresh per run: never a real signing key.
FEST_PASS_SIGNING_KEYS = [f"test1:{secrets.token_urlsafe(32)}"]
CONFIRMATION_TOKEN_SECRET = "test-confirmation-secret"  # noqa: S105

_RUN_ID = env.str("TEST_RUN_ID", default=secrets.token_hex(4))
TEST_DB_NAME = f"test_campusdrop_{_RUN_ID}"
if not TEST_DB_NAME.startswith("test_"):  # pragma: no cover - defensive
    raise ImproperlyConfigured("Test database name must start with 'test_'.")

DATABASES = {
    "default": build_database(
        env.str("TEST_DATABASE_URL", default="postgres://postgres@localhost:5432/postgres"),
        sslmode=env.str("DB_SSLMODE", default="prefer"),
    )
}
DATABASES["default"]["CONN_MAX_AGE"] = 0
DATABASES["default"]["TEST"] = {"NAME": TEST_DB_NAME}
if not DATABASES["default"]["TEST"]["NAME"].startswith("test_"):  # pragma: no cover
    raise ImproperlyConfigured("Refusing to use a test database whose name lacks 'test_'.")

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
