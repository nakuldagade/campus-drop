import re

import pytest
from django.contrib.sessions.models import Session
from django.core import mail

from core.models import User
from core.testing import ApiClient, last_code

EMAIL = "student@svkmmumbai.onmicrosoft.com"
pytestmark = pytest.mark.django_db
PROBLEM = "application/problem+json"


def sign_in(api: ApiClient, email: str = EMAIL):
    api.fetch_csrf()
    assert api.post("/auth/email/start", {"email": email}).status_code == 202
    res = api.post("/auth/email/verify", {"email": email, "code": last_code()})
    if res.status_code == 200:
        api.csrf_token = res.json()["csrf_token"]  # the token rotates on login
    return res


def test_csrf_endpoint_sets_cookie_and_returns_token(api: ApiClient) -> None:
    res = api.http.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    assert res.json()["csrf_token"]
    assert "csrftoken" in res.cookies


def test_anonymous_post_without_csrf_is_rejected_as_problem(api: ApiClient) -> None:
    res = api.post("/auth/email/start", {"email": EMAIL})
    assert res.status_code == 403
    assert res["Content-Type"] == PROBLEM
    body = res.json()
    assert body["type"] == "urn:campus-drop:problem:csrf-failed"
    assert body["correlation_id"] == res["X-Request-ID"]
    assert not mail.outbox


def test_wrong_csrf_token_rejected(api: ApiClient) -> None:
    api.fetch_csrf()
    res = api.post("/auth/email/start", {"email": EMAIL}, **{"X-CSRFToken": "nope"})
    assert res.status_code == 403


def test_start_returns_202_contract(api: ApiClient) -> None:
    api.fetch_csrf()
    res = api.post("/auth/email/start", {"email": f" {EMAIL.upper()} "})
    assert res.status_code == 202
    assert res.json() == {"status": "sent", "expires_in_seconds": 600, "resend_after_seconds": 60}
    assert res["Cache-Control"] == "no-store"


def test_start_domain_not_allowed(api: ApiClient) -> None:
    api.fetch_csrf()
    res = api.post("/auth/email/start", {"email": "x@gmail.com"})
    assert res.status_code == 422
    body = res.json()
    assert body["type"].endswith("email-domain-not-allowed")
    assert "@svkmmumbai.onmicrosoft.com" in body["detail"]


def test_start_validation_error_shape_never_echoes_input(api: ApiClient) -> None:
    api.fetch_csrf()
    res = api.post("/auth/email/start", {"email": "not-an-email"})
    assert res.status_code == 422
    body = res.json()
    assert body["type"].endswith("validation-error")
    assert body["errors"] and set(body["errors"][0]) == {"loc", "msg", "type"}
    assert body["errors"][0]["loc"] == ["body", "email"]
    assert "not-an-email" not in res.content.decode()


def test_cooldown_returns_429_with_retry_after(api: ApiClient) -> None:
    api.fetch_csrf()
    api.post("/auth/email/start", {"email": EMAIL})
    res = api.post("/auth/email/start", {"email": EMAIL})
    assert res.status_code == 429
    assert res.json()["type"].endswith("otp-cooldown")
    assert int(res["Retry-After"]) > 0 and res.json()["retry_after_seconds"] > 0


def test_email_failure_is_503(api: ApiClient, settings) -> None:
    settings.EMAIL_BACKEND = "core.tests.brokenmail.BrokenBackend"
    api.fetch_csrf()
    res = api.post("/auth/email/start", {"email": EMAIL})
    assert res.status_code == 503
    assert res.json()["type"].endswith("email-unavailable")


def test_verify_signs_in_with_secure_cookie_flags_and_rotates_csrf(api: ApiClient) -> None:
    old_token = api.fetch_csrf()
    res = sign_in(api)
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["me"]["email"] == EMAIL
    assert body["me"]["profile_complete"] is False
    assert body["me"]["consents"]["essential"]["granted"] is True
    assert body["me"]["consents"]["analytics"]["granted"] is False
    assert body["csrf_token"] and body["csrf_token"] != old_token
    cookie = res.cookies["sessionid"]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"
    assert cookie["secure"] == ""  # test settings are not prod


def test_prod_flags_are_secure() -> None:
    from pathlib import Path

    text = (Path(__file__).parents[2] / "config" / "settings" / "prod.py").read_text()
    assert re.search(r"SESSION_COOKIE_SECURE.*default=True", text)
    assert re.search(r"CSRF_COOKIE_SECURE.*default=True", text)


def test_wrong_code_is_otp_invalid(api: ApiClient) -> None:
    api.fetch_csrf()
    api.post("/auth/email/start", {"email": EMAIL})
    wrong = "000000" if last_code() != "000000" else "111111"
    res = api.post("/auth/email/verify", {"email": EMAIL, "code": wrong})
    assert res.status_code == 400
    assert res.json()["type"].endswith("otp-invalid")


def test_code_must_be_six_digits(api: ApiClient) -> None:
    api.fetch_csrf()
    res = api.post("/auth/email/verify", {"email": EMAIL, "code": "12ab56"})
    assert res.status_code == 422


def test_five_wrong_codes_gives_attempts_exceeded(api: ApiClient) -> None:
    api.fetch_csrf()
    api.post("/auth/email/start", {"email": EMAIL})
    wrong = "000000" if last_code() != "000000" else "111111"
    statuses = [api.post("/auth/email/verify", {"email": EMAIL, "code": wrong}) for _ in range(5)]
    assert [r.status_code for r in statuses] == [400, 400, 400, 400, 429]
    assert statuses[-1].json()["type"].endswith("otp-attempts-exceeded")


def test_verify_ip_limit_is_abuse_level(api: ApiClient) -> None:
    from unittest import mock

    from core import ratelimit

    api.fetch_csrf()
    with mock.patch("core.api.ratelimit.enforce", wraps=ratelimit.enforce) as spy:
        api.post("/auth/email/verify", {"email": EMAIL, "code": "123456"})
    assert spy.call_args.args[1:3] == ("auth-email-verify", "200/h")


def test_disabled_account_is_403(api: ApiClient) -> None:
    User.objects.create_user(EMAIL, is_active=False)
    res = sign_in(api)
    assert res.status_code == 403
    assert res.json()["type"].endswith("account-disabled")


def test_logout_ends_session_and_is_idempotent(api: ApiClient) -> None:
    sign_in(api)
    assert api.get("/me").status_code == 200
    assert api.post("/auth/logout").status_code == 204
    assert api.get("/me").status_code == 401
    api.fetch_csrf()
    assert api.post("/auth/logout").status_code == 204  # anonymous no-op


def test_logout_requires_csrf(api: ApiClient) -> None:
    assert api.post("/auth/logout").status_code == 403


def test_me_requires_session(api: ApiClient) -> None:
    res = api.get("/me")
    assert res.status_code == 401
    assert res.json()["type"].endswith("unauthenticated")
    assert not Session.objects.exists()


def test_request_id_echoed_when_valid_else_replaced(api: ApiClient) -> None:
    good = api.get("/healthz", **{"X-Request-ID": "abc-12345678"})
    assert good["X-Request-ID"] == "abc-12345678"
    bad = api.get("/healthz", **{"X-Request-ID": "bad id!"})
    assert bad["X-Request-ID"] != "bad id!" and len(bad["X-Request-ID"]) == 36
