"""Core router: auth, me, export, delete, health. Handlers are thin; logic is in core.services."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import alogin, alogout
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from ninja import Router, Status

from core import ratelimit
from core.auth import SessionAuth
from core.schemas import (
    CsrfOut,
    EmailStartIn,
    EmailStartOut,
    EmailVerifyIn,
    EmailVerifyOut,
    ExportOut,
    HealthOut,
    MeOut,
    MeUpdateIn,
    ProblemOut,
    ReadyChecks,
    ReadyCopilot,
    ReadyOut,
)
from core.services import account, copilot_bridge, drop_bridge, health, otp, swiggy_bridge
from core.services.profile import ProfileUpdate, build_me, update_profile

if TYPE_CHECKING:
    from core.models import User

router = Router(tags=["core"])
auth = SessionAuth()

P401 = {401: ProblemOut}
P429 = {429: ProblemOut}


def _user(request: HttpRequest) -> User:
    return cast("User", request.auth)  # type: ignore[attr-defined]


@router.get(
    "/auth/csrf",
    response={200: CsrfOut, **P429},
    summary="Issue a CSRF token and set the csrftoken cookie",
    operation_id="auth_csrf",
)
async def auth_csrf(request: HttpRequest) -> CsrfOut:
    await ratelimit.enforce(request, "auth-csrf", "60/m")
    return CsrfOut(csrf_token=get_token(request))


@router.post(
    "/auth/email/start",
    response={202: EmailStartOut, 422: ProblemOut, 429: ProblemOut, 503: ProblemOut},
    summary="Email a 6-digit sign-in code",
    operation_id="auth_email_start",
)
async def auth_email_start(request: HttpRequest, payload: EmailStartIn) -> Status[EmailStartOut]:
    started = await sync_to_async(otp.start_otp)(payload.email, ratelimit.client_ip(request))
    return Status(
        202,
        EmailStartOut(
            status="sent",
            expires_in_seconds=started.expires_in_seconds,
            resend_after_seconds=started.resend_after_seconds,
        ),
    )


@router.post(
    "/auth/email/verify",
    response={
        200: EmailVerifyOut,
        400: ProblemOut,
        403: ProblemOut,
        422: ProblemOut,
        429: ProblemOut,
    },
    summary="Verify the code and sign in (or sign up)",
    operation_id="auth_email_verify",
)
async def auth_email_verify(request: HttpRequest, payload: EmailVerifyIn) -> EmailVerifyOut:
    await ratelimit.enforce(request, "auth-email-verify", "200/h")
    user, _created = await sync_to_async(otp.verify_otp)(payload.email, payload.code)
    await alogin(request, user)  # rotates session key and CSRF token
    me = await sync_to_async(build_me)(user)
    return EmailVerifyOut(me=MeOut.model_validate(me), csrf_token=get_token(request))


@router.post(
    "/auth/logout",
    response={204: None, **P429},
    summary="Sign out (does not disconnect Swiggy)",
    operation_id="auth_logout",
)
async def auth_logout(request: HttpRequest) -> Status[None]:
    await ratelimit.enforce(request, "auth-logout", "30/m")
    await alogout(request)
    return Status(204, None)


@router.get(
    "/me",
    auth=auth,
    response={200: MeOut, **P401, **P429},
    summary="Current user",
    operation_id="me_get",
)
async def me_get(request: HttpRequest) -> MeOut:
    await ratelimit.enforce(request, "me-get", "120/m", per="user")
    return MeOut.model_validate(await sync_to_async(build_me)(_user(request)))


@router.patch(
    "/me",
    auth=auth,
    response={200: MeOut, **P401, 422: ProblemOut, **P429},
    summary="Update profile, diet preferences and analytics consent",
    operation_id="me_update",
)
async def me_update(request: HttpRequest, payload: MeUpdateIn) -> MeOut:
    await ratelimit.enforce(request, "me-update", "30/m", per="user")
    sent = payload.model_fields_set
    update = ProfileUpdate()
    if "display_name" in sent:
        update.display_name = payload.display_name
    if "section_id" in sent:
        update.section_id = payload.section_id
    if "diet_preferences" in sent:
        update.diet_preferences = payload.diet_preferences
    if "consents" in sent and payload.consents is not None:
        update.analytics = payload.consents.analytics
    user = _user(request)

    def work() -> dict[str, Any]:
        update_profile(user, update)
        return build_me(user)

    return MeOut.model_validate(await sync_to_async(work)())


@router.get(
    "/me/export",
    auth=auth,
    response={200: ExportOut, **P401, **P429},
    summary="Download everything we hold about you (JSON)",
    operation_id="me_export",
)
async def me_export(request: HttpRequest) -> HttpResponse:
    await ratelimit.enforce(request, "me-export", "5/h", per="user")
    data = await sync_to_async(account.export_user)(_user(request))
    body = ExportOut.model_validate(data, from_attributes=True).model_dump_json()
    response = HttpResponse(body, content_type="application/json")
    stamp = timezone.now().strftime("%Y%m%d")
    response["Content-Disposition"] = f'attachment; filename="campus-drop-export-{stamp}.json"'
    return response


@router.delete(
    "/me",
    auth=auth,
    response={204: None, **P401, **P429},
    summary="Delete your account and all derived data",
    operation_id="me_delete",
)
async def me_delete(request: HttpRequest) -> Status[None]:
    await ratelimit.enforce(request, "me-delete", "3/h", per="user")
    user = _user(request)
    await drop_bridge.cancel_hosted_rooms(user)  # first: the cart flush needs the Swiggy token
    await swiggy_bridge.revoke_for_user(user)  # best effort; never blocks deletion
    await sync_to_async(account.delete_account)(user)
    await request.session.aflush()
    return Status(204, None)


@router.get(
    "/healthz",
    response=HealthOut,
    summary="Liveness probe",
    operation_id="healthz",
)
async def healthz(request: HttpRequest) -> HealthOut:
    return HealthOut(status="ok")


@router.get(
    "/readyz",
    response={200: ReadyOut, 503: ReadyOut, 429: ProblemOut},
    summary="Readiness probe (database and MCP base reachability)",
    operation_id="readyz",
)
async def readyz(request: HttpRequest) -> Status[ReadyOut]:
    await ratelimit.enforce(request, "readyz", "30/m")
    db_ok = await health.check_database()
    mcp_ok = await health.check_mcp_base()
    ready = db_ok and mcp_ok
    out = ReadyOut(
        status="ready" if ready else "not_ready",
        mcp_mode="live" if settings.MCP_MODE == "live" else "fake",
        checks=ReadyChecks(database="ok" if db_ok else "fail", mcp_base="ok" if mcp_ok else "fail"),
        copilot=ReadyCopilot.model_validate(copilot_bridge.readiness()),
    )
    return Status(200 if ready else 503, out)
