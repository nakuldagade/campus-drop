"""Campus router: GET campus/sections."""

from __future__ import annotations

from typing import TYPE_CHECKING

from asgiref.sync import sync_to_async
from ninja import Router

from campus.schemas import SectionsOut
from campus.services.sections import list_active_sections
from core.auth import SessionAuth
from core.ratelimit import enforce
from core.schemas import ProblemOut

if TYPE_CHECKING:
    from django.http import HttpRequest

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
