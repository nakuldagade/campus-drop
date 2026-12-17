"""Async-friendly wrapper over django-ratelimit (Django DB cache, ADR 0002).

django-ratelimit's decorators are sync-only, so handlers call `enforce()` instead.
Limits are per signed-in user, or per client IP for anonymous endpoints.
"""

from __future__ import annotations

import ipaddress
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django_ratelimit.core import get_usage

from core.errors import RateLimited

if TYPE_CHECKING:
    from django.http import HttpRequest


_FALLBACK_IP = "0.0.0.0"  # noqa: S104 - sentinel, not a bind


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: HttpRequest) -> str:
    """The caller's IP.

    With TRUSTED_PROXY_COUNT = N > 0 the app sits behind N proxies, each appending its peer to
    X-Forwarded-For, so the real client is the Nth entry from the right. Anything further left is
    client-controlled and ignored. With N = 0 (dev, test) X-Forwarded-For is never read.
    Malformed or too-short headers fall back to REMOTE_ADDR.
    """
    remote = request.META.get("REMOTE_ADDR") or _FALLBACK_IP
    trusted = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0))
    if trusted > 0:
        hops = [h for h in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if h.strip()]
        if len(hops) >= trusted:
            resolved = _valid_ip(hops[-trusted])
            if resolved is not None:
                return resolved
    return str(remote)


def _ip_key(group: str, request: HttpRequest) -> str:
    return client_ip(request)


def _user_key(group: str, request: HttpRequest) -> str:
    auth: Any = getattr(request, "auth", None)
    return str(auth.pk) if auth is not None else client_ip(request)


def _check(request: HttpRequest, group: str, rate: str, per: str) -> tuple[bool, int]:
    usage = get_usage(
        request,
        group=group,
        key=_user_key if per == "user" else _ip_key,
        rate=rate,
        increment=True,
    )
    if usage is None:
        return False, 0
    return bool(usage["should_limit"]), max(int(usage["time_left"]), 1)


async def enforce(request: HttpRequest, group: str, rate: str, *, per: str = "ip") -> None:
    """Count this request; raise RateLimited (429 + Retry-After) when over `rate` ('5/h')."""
    limited, wait = await sync_to_async(_check)(request, group, rate, per)
    if limited:
        raise RateLimited(retry_after_seconds=wait)
