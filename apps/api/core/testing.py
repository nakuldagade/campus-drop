"""Shared pytest fixtures and helpers (registered by the root conftest). Test-only code."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from django.core import mail
from django.test import Client

from campus.models import BreakSlot, Campus, Section
from core.models import User
from core.services import provider_health

API = "/api/v1"
CODE_RE = re.compile(r"\b(\d{6})\b")


class ApiClient:
    """JSON client with CSRF enforcement on, like a browser."""

    def __init__(self) -> None:
        self.http = Client(enforce_csrf_checks=True)
        self.csrf_token: str | None = None

    def _headers(self, unsafe: bool, extra: dict[str, str] | None) -> dict[str, str]:
        headers = dict(extra or {})
        if unsafe and self.csrf_token and "X-CSRFToken" not in headers:
            headers["X-CSRFToken"] = self.csrf_token
        return {f"HTTP_{k.upper().replace('-', '_')}": v for k, v in headers.items()}

    def fetch_csrf(self) -> str:
        token: str = self.http.get(f"{API}/auth/csrf").json()["csrf_token"]
        self.csrf_token = token
        return token

    def get(self, path: str, **headers: str) -> Any:
        return self.http.get(f"{API}{path}", **self._headers(False, headers))

    def _send(self, method: str, path: str, body: Any, headers: dict[str, str] | None) -> Any:
        fn = getattr(self.http, method)
        kwargs = self._headers(True, headers)
        if body is not None:
            return fn(
                f"{API}{path}", data=json.dumps(body), content_type="application/json", **kwargs
            )
        return fn(f"{API}{path}", **kwargs)

    def post(self, path: str, body: Any = None, **headers: str) -> Any:
        return self._send("post", path, body, headers)

    def patch(self, path: str, body: Any = None, **headers: str) -> Any:
        return self._send("patch", path, body, headers)

    def delete(self, path: str, **headers: str) -> Any:
        return self._send("delete", path, None, headers)

    def login(self, user: User) -> ApiClient:
        self.http.force_login(user)
        self.fetch_csrf()
        return self


def last_code() -> str:
    match = CODE_RE.search(mail.outbox[-1].body)
    assert match, "no 6-digit code in the last email"
    return match.group(1)


@pytest.fixture(autouse=True)
def _clean_mail() -> None:
    mail.outbox.clear()


@pytest.fixture(autouse=True)
def _clean_provider_health() -> None:
    """Provider health is process-wide; no test sees another test's outcomes."""
    provider_health.reset()


@pytest.fixture
def api() -> ApiClient:
    return ApiClient()


@pytest.fixture
def campus(db: None) -> Campus:
    return Campus.objects.create(code="DJSCE", name="SVKM DJSCE, Mumbai (test)", is_demo=True)


@pytest.fixture
def section(campus: Campus) -> Section:
    s = Section.objects.create(campus=campus, code="A1", name="Section A1")
    BreakSlot.objects.create(section=s, weekday=0, start_time="11:30", end_time="12:00")
    return s


@pytest.fixture
def user(db: None) -> User:
    return User.objects.create_user("student@svkmmumbai.onmicrosoft.com")


@pytest.fixture
def signed_in(api: ApiClient, user: User) -> ApiClient:
    return api.login(user)
