"""Campus router: GET campus/sections."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from asgiref.sync import sync_to_async
from ninja import Router

from campus.schemas import DropDetailOut, SectionsOut, TodayOut
from campus.services import today
from campus.services.sections import list_active_sections
from core.auth import SessionAuth
from core.errors import NotFound
from core.ratelimit import enforce
from core.schemas import ProblemOut

if TYPE_CHECKING:
    from django.http import HttpRequest

    from core.models import User

router = Router(tags=["campus"])


@router.get(
    "/sections",
    auth=SessionAuth(),
    response={200: SectionsOut, 401: ProblemOut, 429: ProblemOut},
    summary="List active campus sections with break slots",
    operation_id="campus_sections_list",
)
async def campus_sections_list(request: HttpRequest) -> SectionsOut:
    await enforce(request, "campus-sections", "60/m", per="user")
    sections = await sync_to_async(list_active_sections)()
    return SectionsOut(sections=sections)  # type: ignore[arg-type]


@router.get(
    "/today",
    auth=SessionAuth(),
    response={200: TodayOut, 401: ProblemOut, 422: ProblemOut, 429: ProblemOut},
    summary="Today's drop windows and my drop",
    operation_id="campus_today",
)
async def campus_today(request: HttpRequest, date: dt.date | None = None) -> Any:
    await enforce(request, "campus-today", "60/m", per="user")
    user = cast("User", request.auth)  # type: ignore[attr-defined]
    return await sync_to_async(today.today_view)(user, date)


drops_router = Router(tags=["campus"])


@drops_router.get(
    "/{drop_id}",
    auth=SessionAuth(),
    response={200: DropDetailOut, 401: ProblemOut, 404: ProblemOut, 429: ProblemOut},
    summary="One drop window with the labelled pooling manifest",
    operation_id="drop_get",
)
async def drop_get(request: HttpRequest, drop_id: UUID) -> Any:
    await enforce(request, "drop-get", "60/m", per="user")
    user = cast("User", request.auth)  # type: ignore[attr-defined]
    detail = await sync_to_async(today.drop_detail)(user, drop_id)
    if detail is None:
        raise NotFound()
    return detail
