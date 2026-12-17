"""The web app is a different origin: the preflight must allow every header it sends."""

from __future__ import annotations

import pytest
from django.conf import settings
from django.test import Client


@pytest.mark.parametrize("header", ["idempotency-key", "if-match", "x-csrftoken", "content-type"])
def test_preflight_allows_the_headers_the_web_app_sends(header: str) -> None:
    response = Client().options(
        "/api/v1/rooms",
        headers={
            "Origin": settings.FRONTEND_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": header,
        },
    )
    assert header in response["Access-Control-Allow-Headers"]
