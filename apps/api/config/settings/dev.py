"""Local development settings."""

from .base import *
from .base import COLLEGE_EMAIL_DOMAINS, env

DEBUG = True
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="dev-only-insecure-key-do-not-use-elsewhere")
EMAIL_BACKEND = env.str("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")

# Seeded demo users sign in with @example.edu (ADR 0002). Dev only; prod and test never add it.
if "example.edu" not in COLLEGE_EMAIL_DOMAINS:
    COLLEGE_EMAIL_DOMAINS = [*COLLEGE_EMAIL_DOMAINS, "example.edu"]
