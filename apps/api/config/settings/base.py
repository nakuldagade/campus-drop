"""Base settings shared by dev, prod and test. All config comes from env (django-environ).

Database rules (ADR 0003): runtime uses DATABASE_URL (Supabase transaction pooler); migrations
set DB_USE_DIRECT=1 to use DIRECT_DATABASE_URL instead. One alias only.
"""

from pathlib import Path
from typing import Any

import environ
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent.parent

env = environ.Env()
# Optional local .env at the repo root. Real environment variables win over the file.
environ.Env.read_env(str(REPO_ROOT / ".env"), overwrite=False)

DEBUG = False
SECRET_KEY: str = env.str("DJANGO_SECRET_KEY", default="")
ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "core",
    "swiggy",
    "campus",
    "drop",
    "copilot",
    "fest",
]

MIDDLEWARE = [
    "core.middleware.CorrelationIdMiddleware",  # outermost: every response gets X-Request-ID
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "core.middleware.ApiCsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = None

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ---- Database (Supabase Postgres, ADR 0003) --------------------------------------------------
_LOCAL_DB_URL = "postgres://postgres@localhost:5432/postgres"


def build_database(url: str, *, sslmode: str) -> dict[str, Any]:
    """Parse a postgres URL into a Django DATABASES entry with pooler-safe options."""
    cfg: dict[str, Any] = dict(env.db_url_config(url))
    cfg["ENGINE"] = "django.db.backends.postgresql"
    cfg["DISABLE_SERVER_SIDE_CURSORS"] = True  # transaction pooler: no cursors past a txn
    # Persistent connections are not reused under ASGI and pile up until the pooler refuses more.
    cfg["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=0)
    cfg["CONN_HEALTH_CHECKS"] = True
    cfg["OPTIONS"] = {
        "prepare_threshold": None,  # transaction pooler: no prepared statements
        "sslmode": sslmode,
    }
    return cfg


DB_USE_DIRECT = env.bool("DB_USE_DIRECT", default=False)
DB_SSLMODE = env.str("DB_SSLMODE", default="require")
_db_url = (
    env.str("DIRECT_DATABASE_URL", default=_LOCAL_DB_URL)
    if DB_USE_DIRECT
    else env.str("DATABASE_URL", default=_LOCAL_DB_URL)
)
DATABASES = {"default": build_database(_db_url, sslmode=DB_SSLMODE)}

# ---- Auth / sessions / CSRF / CORS (ADR 0002, 0008) ------------------------------------------
AUTH_USER_MODEL = "core.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
SESSION_COOKIE_AGE = 7 * 24 * 3600
CSRF_FAILURE_VIEW = "core.errors.csrf_failure_view"
# Email uniqueness is enforced case-insensitively by a Lower(email) constraint (core.User.Meta).
SILENCED_SYSTEM_CHECKS = ["auth.E003"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = env.str("SESSION_COOKIE_SAMESITE", default="Lax")
CSRF_COOKIE_SAMESITE = env.str("CSRF_COOKIE_SAMESITE", default="Lax")
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=False)
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=False)

FRONTEND_ORIGIN: str = env.str("FRONTEND_ORIGIN", default="http://localhost:5173")
CSRF_TRUSTED_ORIGINS: list[str] = env.list("CSRF_TRUSTED_ORIGINS", default=[FRONTEND_ORIGIN])
CORS_ALLOWED_ORIGINS = [FRONTEND_ORIGIN]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [*default_headers, "idempotency-key", "if-match"]  # the SPA sends both
CORS_EXPOSE_HEADERS = ["X-Request-ID", "X-Room-Version", "Retry-After", "Content-Disposition"]

# ---- App config -------------------------------------------------------------------------------
MCP_MODE: str = env.str("MCP_MODE", default="fake")
SWIGGY_MCP_BASE: str = env.str("SWIGGY_MCP_BASE", default="http://localhost:8765")
SWIGGY_OAUTH_REDIRECT_URI: str = env.str(
    "SWIGGY_OAUTH_REDIRECT_URI", default="http://localhost:8000/api/v1/auth/swiggy/callback"
)
SWIGGY_OAUTH_SCOPES: str = env.str(
    "SWIGGY_OAUTH_SCOPES", default="mcp:tools mcp:resources mcp:prompts"
)
COLLEGE_EMAIL_DOMAINS: list[str] = env.list(
    "COLLEGE_EMAIL_DOMAINS", default=["svkmmumbai.onmicrosoft.com"]
)
FERNET_KEYS: list[str] = env.list("FERNET_KEYS", default=[])
HASH_PEPPER: str = env.str("HASH_PEPPER", default="")
CONFIRMATION_TOKEN_SECRET: str = env.str("CONFIRMATION_TOKEN_SECRET", default="")

CONSENT_VERSION: str = env.str("CONSENT_VERSION", default="2026-12-15")
DEFAULT_FROM_EMAIL: str = env.str("DEFAULT_FROM_EMAIL", default="noreply@localhost")
EMAIL_BACKEND = env.str("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
EMAIL_HOST: str = env.str("EMAIL_HOST", default="localhost")
EMAIL_PORT: int = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS: bool = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_HOST_USER: str = env.str("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD: str = env.str("EMAIL_HOST_PASSWORD", default="")
EMAIL_TIMEOUT = 10

ADMIN_ENABLED: bool = env.bool("ADMIN_ENABLED", default=True)  # prod default is False

# ---- Cache / rate limits (ADR 0002: Django DB cache, no Redis) ---------------------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",  # table managed by core.CacheEntry
    }
}
RATELIMIT_USE_CACHE = "default"
# Number of reverse proxies in front of the app. 0 = trust REMOTE_ADDR only (X-Forwarded-For is
# client-controlled and ignored). Set in prod to the real hop count.
TRUSTED_PROXY_COUNT: int = env.int("TRUSTED_PROXY_COUNT", default=0)
RATELIMIT_IP_META_KEY = "core.ratelimit.client_ip"
# Accepted for the pilot (ADR 0002): DatabaseCache incr is get-then-set, so concurrent requests can
# under-count a little. OTP guessing stays bounded by the per-row attempts counter in core.otp.

# An IN_PROGRESS idempotency row older than this is treated as a crashed attempt and reclaimable.
IDEMPOTENCY_IN_PROGRESS_TTL_SECONDS: int = env.int(
    "IDEMPOTENCY_IN_PROGRESS_TTL_SECONDS", default=120
)
REVOKED_CONNECTION_RETENTION_DAYS: int = env.int("REVOKED_CONNECTION_RETENTION_DAYS", default=30)

# ---- Logging: structlog JSON with key redaction, wired in core.logging.configure_logging() ----
LOG_LEVEL: str = env.str("LOG_LEVEL", default="INFO")

# ---- i18n / static ----------------------------------------------------------------------------
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- M1 Campus Drop (docs/api-contract-m1.md section 6) ---------------------------------------
DROP_DELIVERY_OFFSET_MIN: int = env.int("DROP_DELIVERY_OFFSET_MIN", default=5)
DROP_CUTOFF_LEAD_MIN: int = env.int("DROP_CUTOFF_LEAD_MIN", default=35)
# Our product rule, not a Swiggy limit; never raise above 100000 without an ADR.
DROP_CART_CAP_PAISE: int = min(env.int("DROP_CART_CAP_PAISE", default=100_000), 100_000)
CONFIRMATION_TOKEN_TTL_SECONDS: int = env.int("CONFIRMATION_TOKEN_TTL_SECONDS", default=300)
PAYMENT_POLL_MIN_MS: int = max(env.int("PAYMENT_POLL_MIN_MS", default=5000), 5000)
PAYMENT_WALL_CLOCK_CAP_SECONDS: int = env.int("PAYMENT_WALL_CLOCK_CAP_SECONDS", default=300)
TRACK_POLL_MIN_SECONDS: int = max(env.int("TRACK_POLL_MIN_SECONDS", default=10), 10)
PLACEMENT_RECONCILE_WINDOW_SECONDS: int = env.int("PLACEMENT_RECONCILE_WINDOW_SECONDS", default=600)

# ---- M3 Fest Mode (docs/api-contract-m3.md section 5) -----------------------------------------
# "kid:<b64url 32-byte Ed25519 seed>,..." first is active, the rest verify only (ADR 0020).
FEST_PASS_SIGNING_KEYS: list[str] = env.list("FEST_PASS_SIGNING_KEYS", default=[])
FEST_PASS_VALID_GRACE_HOURS: int = env.int("FEST_PASS_VALID_GRACE_HOURS", default=6)
FEST_PREORDER_SLOT_CUTOFF_MIN: int = env.int("FEST_PREORDER_SLOT_CUTOFF_MIN", default=15)
FEST_MAX_ACTIVE_PREORDERS: int = env.int("FEST_MAX_ACTIVE_PREORDERS", default=3)
DINEOUT_MAX_GUESTS: int = min(env.int("DINEOUT_MAX_GUESTS", default=10), 20)
SCENES_MAX_GUESTS: int = min(env.int("SCENES_MAX_GUESTS", default=10), 20)
