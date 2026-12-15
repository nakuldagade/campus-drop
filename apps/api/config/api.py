"""NinjaAPI instance: mounts the feature routers and installs the problem+json handlers."""

from django.conf import settings
from ninja import NinjaAPI

from campus.api import router as campus_router
from core.api import router as core_router
from core.errors import register_handlers

api = NinjaAPI(
    title="Campus Drop API",
    version="1.0.0",
    urls_namespace="v1",
    docs_url="/docs" if settings.DEBUG else None,
)
register_handlers(api)

api.add_router("/", core_router)
api.add_router("/campus", campus_router)

# TODO(swiggy): drop the guard once apps/api/swiggy/api.py lands. The dev tools route must be
# 404 (and absent from OpenAPI) unless DEBUG; that gating lives in the swiggy router.
try:
    from swiggy.api import callback_router as swiggy_callback_router  # type: ignore[import-not-found,unused-ignore]
    from swiggy.api import router as swiggy_router  # type: ignore[import-not-found,unused-ignore]
except ImportError:  # pragma: no cover - swiggy/api.py not merged yet
    pass
else:
    api.add_router("/", swiggy_router)
    api.add_router("/", swiggy_callback_router)
