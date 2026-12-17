import json

import structlog

from core.logging import configure_logging, redact_sensitive


def test_redaction_drops_sensitive_keys_at_any_depth() -> None:
    event = {
        "event": "x",
        "tool": "search_restaurants",
        "hashed_user": "abc",
        "duration_ms": 5,
        "access_token": "t",
        "Authorization": "Bearer z",
        "client_secret": "s",
        "password": "p",
        "code_verifier": "v",
        "otp_code": "123456",
        "email": "a@b.co",
        "user_email": "a@b.co",
        "nested": {"refresh_token": "r", "ok": 1, "deep": [{"EMAIL": "x", "keep": 2}]},
    }
    out = redact_sensitive(None, "info", event)
    assert out == {
        "event": "x",
        "tool": "search_restaurants",
        "hashed_user": "abc",
        "duration_ms": 5,
        "nested": {"ok": 1, "deep": [{"keep": 2}]},
    }


def test_pipeline_emits_json_without_secrets(capsys) -> None:
    configure_logging()
    structlog.contextvars.bind_contextvars(correlation_id="cid-12345678")
    try:
        structlog.get_logger("t").info("login", email="a@b.co", token="x", status="ok")
        import logging

        logging.getLogger("stdlib").warning("plain message")
    finally:
        structlog.contextvars.clear_contextvars()
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    first = next(line for line in lines if line["event"] == "login")
    assert first["correlation_id"] == "cid-12345678" and first["status"] == "ok"
    assert "email" not in first and "token" not in first
    assert any(line["event"] == "plain message" for line in lines)


def test_configure_is_idempotent() -> None:
    import logging

    configure_logging()
    configure_logging()
    named = [h for h in logging.getLogger().handlers if h.get_name() == "campus-drop-json"]
    assert len(named) == 1


def test_widened_redaction_and_exception_dropping(settings: object) -> None:
    from django.test.utils import override_settings

    from core.logging import drop_request_exceptions

    redacted = redact_sensitive(
        None,
        "info",
        {
            "event": "x",
            "code": "1",
            "state": "2",
            "cookie": "c",
            "session_key": "s",
            "phone": "p",
            "address": "a",
            "code_verifier": "v",
            "error_class": "E",
        },
    )
    assert redacted == {"event": "x", "error_class": "E"}
    event = {"logger": "django.request", "exc_info": True, "exception": "boom"}
    with override_settings(DEBUG=False):
        assert drop_request_exceptions(None, "error", dict(event)) == {"logger": "django.request"}
    with override_settings(DEBUG=True):
        assert drop_request_exceptions(None, "error", dict(event)) == event
