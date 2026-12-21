"""Vercel entry point: exposes the Django ASGI application as `app`.

Vercel's Python runtime looks for an ASGI/WSGI object named `app` in api/index.py. The project root
on Vercel is apps/api, so `config` is importable. Set DJANGO_SETTINGS_MODULE=config.settings.prod in
the Vercel project environment (see docs/DEPLOY-VERCEL.md).
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

from config.asgi import application as app  # noqa: E402

__all__ = ["app"]
