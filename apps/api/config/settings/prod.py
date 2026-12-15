"""Production settings. Fails to boot when required env is missing (ADR 0008)."""

from django.core.exceptions import ImproperlyConfigured

from .base import *
from .base import env

DEBUG = False

# env.<type>(name) with no default raises ImproperlyConfigured when unset.
SECRET_KEY = env.str("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
FRONTEND_ORIGIN = env.str("FRONTEND_ORIGIN")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS")
CORS_ALLOWED_ORIGINS = [FRONTEND_ORIGIN]
SWIGGY_OAUTH_REDIRECT_URI = env.str("SWIGGY_OAUTH_REDIRECT_URI")
SWIGGY_MCP_BASE = env.str("SWIGGY_MCP_BASE")
MCP_MODE = env.str("MCP_MODE")
FERNET_KEYS = env.list("FERNET_KEYS")
HASH_PEPPER = env.str("HASH_PEPPER")
CONFIRMATION_TOKEN_SECRET = env.str("CONFIRMATION_TOKEN_SECRET")
# DATABASE_URL must be set explicitly (base falls back to a local URL for dev and test only).
DATABASES["default"] = build_database(
    env.str("DIRECT_DATABASE_URL" if DB_USE_DIRECT else "DATABASE_URL"),
    sslmode=DB_SSLMODE,
)

SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=True)
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)

if not SWIGGY_OAUTH_REDIRECT_URI.startswith("https://"):
    raise ImproperlyConfigured("SWIGGY_OAUTH_REDIRECT_URI must be HTTPS in production.")
if MCP_MODE not in {"fake", "live"}:
    raise ImproperlyConfigured("MCP_MODE must be 'fake' or 'live'.")
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be at least 32 characters.")
if not FERNET_KEYS:
    raise ImproperlyConfigured("FERNET_KEYS must contain at least one key.")
