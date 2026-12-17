"""Fest event page, pass registration (idempotent, capacity-safe) and gate check-in."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.errors import Forbidden
from core.models import Role, RoleName
from drop.errors import ProfileIncomplete
from fest.errors import EventNotFound, PassesExhausted, RegistrationClosed
from fest.models import FestEvent, FestPass
from fest.services import keys

if TYPE_CHECKING:
    from core.models import User

IST = ZoneInfo("Asia/Kolkata")
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
VERIFIER_ROLES = (RoleName.VOLUNTEER, RoleName.MARSHAL, RoleName.ADMIN)
OFFLINE_SYNC_WINDOW = timedelta(days=7)
SCENES_LISTING = {
    "available": False,
    "label": "Needs Swiggy integration",
    "detail": "Listing Trinity on Swiggy Scenes needs Swiggy's partner onboarding.",
}


def get_event(slug: str) -> FestEvent:
    event = FestEvent.objects.select_related("campus").filter(slug=slug, is_active=True).first()
    if event is None:
        raise EventNotFound()
    return event


def normalise_short_code(text: str) -> str:
    cleaned = text.upper().replace("-", "").replace(" ", "")
    return cleaned.translate(str.maketrans("OIL", "011"))


def _first_name(user: User) -> str:
    parts = user.display_name.split()
    return parts[0][:30] if parts else "Student"


def qr_payload(fest_pass: FestPass) -> str:
    return keys.sign(
        {
            "v": 1,
            "e": fest_pass.event.slug,
            "p": str(fest_pass.pk),
            "c": fest_pass.short_code,
            "n": _first_name(fest_pass.user),
            "vf": int(fest_pass.valid_from.timestamp()),
            "vu": int(fest_pass.valid_until.timestamp()),
        }
    )


def pass_out(fest_pass: FestPass) -> dict[str, Any]:
    code = fest_pass.short_code
    return {
        "id": fest_pass.pk,
        "event_slug": fest_pass.event.slug,
        "event_name": fest_pass.event.name,
        "holder_name": fest_pass.user.display_name or "Student",
        "short_code": f"{code[:4]}-{code[4:]}",
        "qr_payload": qr_payload(fest_pass),
        "valid_from": fest_pass.valid_from,
        "valid_until": fest_pass.valid_until,
        "issued_at": fest_pass.issued_at,
        "checked_in_at": fest_pass.checked_in_at,
        "revoked": fest_pass.revoked_at is not None,
    }


def _user_passes(user: User) -> Any:
    return FestPass.objects.filter(user=user).select_related("event", "user")


def my_passes(user: User) -> dict[str, Any]:
    return {"passes": [pass_out(p) for p in _user_passes(user).order_by("issued_at")]}


def event_page(user: User, slug: str) -> dict[str, Any]:
    event = get_event(slug)
    now = timezone.now()
    mine = _user_passes(user).filter(event=event).first()
    remaining = max(0, event.pass_capacity - event.passes_issued)
    open_now = event.registration_opens_at <= now < event.registration_closes_at
    return {
        "slug": event.slug,
        "name": event.name,
        "campus": {"code": event.campus.code, "name": event.campus.name},
        "starts_on": event.starts_on.isoformat(),
        "ends_on": event.ends_on.isoformat(),
        "venue": event.venue,
        "schedule": list(
            event.schedule.order_by("starts_at", "sort_order").values(
                "id", "starts_at", "ends_at", "title", "location"
            )
        ),
        "registration": {
            "open": open_now and remaining > 0,
            "opens_at": event.registration_opens_at,
            "closes_at": event.registration_closes_at,
            "capacity": event.pass_capacity,
            "issued": event.passes_issued,
            "remaining": remaining,
        },
        "my_pass": pass_out(mine) if mine else None,
        "verify_keys": keys.public_keys(),
        "scenes_listing": SCENES_LISTING,
    }


def _validity(event: FestEvent) -> tuple[datetime, datetime]:
    grace = timedelta(hours=settings.FEST_PASS_VALID_GRACE_HOURS)
    start = datetime.combine(event.starts_on, time.min, tzinfo=IST) - grace
    end = datetime.combine(event.ends_on, time(23, 59), tzinfo=IST) + grace
    return start.astimezone(UTC), end.astimezone(UTC)


def _new_short_code(event: FestEvent) -> str:
    while True:
        code = "".join(secrets.choice(CROCKFORD) for _ in range(8))
        if not FestPass.objects.filter(event=event, short_code=code).exists():
            return code


def register(user: User, slug: str) -> tuple[int, dict[str, Any]]:
    """201 new pass, 200 the existing one. The event row lock serialises capacity and uniqueness."""
    if not (user.display_name and user.section_id):
        raise ProfileIncomplete()
    event = get_event(slug)
    with transaction.atomic():
        event = FestEvent.objects.select_for_update().get(pk=event.pk)
        existing = _user_passes(user).filter(event=event).first()
        if existing is not None:
            return 200, pass_out(existing)
        now = timezone.now()
        if not event.registration_opens_at <= now < event.registration_closes_at:
            raise RegistrationClosed(
                extra={
                    "opens_at": event.registration_opens_at.isoformat(),
                    "closes_at": event.registration_closes_at.isoformat(),
                }
            )
        if event.passes_issued >= event.pass_capacity:
            raise PassesExhausted()
        valid_from, valid_until = _validity(event)
        created = FestPass.objects.create(
            event=event,
            user=user,
            short_code=_new_short_code(event),
            kid=keys.active_kid(),
            issued_at=now,
            valid_from=valid_from,
            valid_until=valid_until,
        )
        event.passes_issued += 1
        event.save(update_fields=["passes_issued", "updated_at"])
    return 201, pass_out(created)


def require_verifier(user: User) -> None:
    if not Role.objects.filter(user=user, role__in=VERIFIER_ROLES).exists():
        raise Forbidden()


def _verdict(
    valid: bool, reason: str, fest_pass: FestPass | None = None, *, first: bool = False
) -> dict[str, Any]:
    return {
        "valid": valid,
        "reason": reason,
        "holder_first_name": _first_name(fest_pass.user) if fest_pass else None,
        "event_slug": fest_pass.event.slug if fest_pass else None,
        "checked_in_at": fest_pass.checked_in_at if fest_pass else None,
        "first_check_in": first,
    }


def _find(token: str | None, short_code: str | None) -> tuple[FestPass | None, str]:
    """(pass, "") or (None, reason)."""
    passes = FestPass.objects.select_related("event", "user")
    if token is not None:
        try:
            pass_id = UUID(str(keys.verify(token)["p"]))
        except keys.BadToken as exc:
            return None, exc.reason
        except (KeyError, ValueError):
            return None, "bad_signature"
        found = passes.filter(pk=pass_id).first()
    else:
        code = normalise_short_code(short_code or "")
        found = passes.filter(short_code=code, event__is_active=True).order_by("-issued_at").first()
    return found, "" if found else "not_found"


def verify_pass(
    user: User,
    *,
    token: str | None,
    short_code: str | None,
    check_in: bool,
    scanned_at: datetime | None,
) -> dict[str, Any]:
    """A verification outcome is always a 200 body; only the first check-in is recorded."""
    require_verifier(user)
    now = timezone.now()
    at = now
    if scanned_at is not None and now - OFFLINE_SYNC_WINDOW <= scanned_at <= now:
        at = scanned_at
    found, reason = _find(token, short_code)
    if found is None:
        return _verdict(False, reason)
    if not found.event.is_active:
        return _verdict(False, "wrong_event")
    with transaction.atomic():
        fest_pass = (
            FestPass.objects.select_for_update(of=("self",))
            .select_related("event", "user")
            .get(pk=found.pk)
        )
        if fest_pass.revoked_at is not None:
            return _verdict(False, "revoked", fest_pass)
        if at < fest_pass.valid_from:
            return _verdict(False, "not_yet_valid", fest_pass)
        if at > fest_pass.valid_until:
            return _verdict(False, "expired", fest_pass)
        first = fest_pass.checked_in_at is None
        if check_in:
            if first:
                fest_pass.checked_in_at = at
                fest_pass.checked_in_by = user
            fest_pass.check_in_count = min(fest_pass.check_in_count + 1, 32767)
            fest_pass.save(update_fields=["checked_in_at", "checked_in_by", "check_in_count"])
    return _verdict(
        True, "ok" if first else "already_checked_in", fest_pass, first=first and check_in
    )
