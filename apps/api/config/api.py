"""NinjaAPI instance. Feature routers are added here by the feature owners."""

from django.conf import settings
from django.http import HttpRequest
from ninja import NinjaAPI, Schema


class HealthOut(Schema):
    status: str


api = NinjaAPI(
    title="Campus Drop API",
    version="1.0.0",
    urls_namespace="v1",
    docs_url="/docs" if settings.DEBUG else None,
)


@api.get("/healthz", response=HealthOut, summary="Liveness probe", operation_id="healthz")
async def healthz(request: HttpRequest) -> HealthOut:  # noqa: ARG001
    return HealthOut(status="ok")
