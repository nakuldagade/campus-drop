"""Session authentication and role checks for Ninja handlers."""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from django.http import HttpRequest
from ninja.security import APIKeyCookie

from core.errors import Forbidden
from core.models import Role, User

T = TypeVar("T")


class SessionAuth(APIKeyCookie):
    """Async Django-session auth. Returns the User or None (-> 401 unauthenticated).

    CSRF is enforced globally by CsrfViewMiddleware (ninja's views are csrf_exempt), so the
    per-auth check is off.
    """

    param_name = "sessionid"

    def __init__(self) -> None:
        super().__init__(csrf=False)

    async def authenticate(self, request: HttpRequest, key: str | None) -> User | None:
        user = await request.auser()
        if user.is_authenticated and user.is_active:
            return user  # type: ignore[return-value,unused-ignore]
        return None


def require_role(
    *roles: str,
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """Decorator for async handlers behind SessionAuth. 'student' means any signed-in user."""

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @functools.wraps(func)
        async def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> T:
            user: User | None = getattr(request, "auth", None)
            if user is None:
                user = await request.auser()  # type: ignore[assignment]
            if user is None or not user.is_authenticated:
                raise Forbidden()
            if (
                "student" not in roles
                and not await Role.objects.filter(user=user, role__in=roles).aexists()
            ):
                raise Forbidden()
            return await func(request, *args, **kwargs)

        return wrapper

    return decorator
