"""Base settings shared by dev, prod and test. All config comes from env (django-environ).

Database rules (ADR 0003): runtime uses DATABASE_URL (Supabase transaction pooler); migrations
set DB_USE_DIRECT=1 to use DIRECT_DATABASE_URL instead. One alias only.
"""

from pathlib import Path
from typing import Any

import environ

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
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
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
    cfg["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)  # 0 on serverless hosts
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
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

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

# ---- i18n / static ----------------------------------------------------------------------------
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
