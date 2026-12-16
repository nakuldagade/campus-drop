"""NinjaAPI instance: mounts the feature routers and installs the problem+json handlers."""

from django.conf import settings
from ninja import NinjaAPI

from campus.api import drops_router as campus_drops_router
from campus.api import router as campus_router
from core.api import router as core_router
from core.errors import register_handlers
from swiggy.api import callback_router as swiggy_callback_router
from swiggy.api import router as swiggy_router

api = NinjaAPI(
    title="Campus Drop API",
    version="1.0.0",
    urls_namespace="v1",
    docs_url="/docs" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)
register_handlers(api)

api.add_router("/", core_router)
api.add_router("/campus", campus_router)
api.add_router("/drops", campus_drops_router)
api.add_router("/", swiggy_router)
api.add_router("/", swiggy_callback_router)
