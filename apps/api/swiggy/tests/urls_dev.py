"""Test-only URLconf that mounts the swiggy router WITH the DEBUG-only dev tools route."""

from django.urls import path
from ninja import NinjaAPI

from core.errors import register_handlers
from swiggy.api import build_router

api = NinjaAPI(urls_namespace="swiggy-dev-test", docs_url=None)
register_handlers(api)
api.add_router("/", build_router(include_dev=True))

urlpatterns = [path("api/v1/", api.urls)]
