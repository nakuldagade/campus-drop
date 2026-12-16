import logging

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


def test_callback_query_values_never_reach_log_output(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    res = Client().get("/api/v1/auth/swiggy/callback?code=SECRETCODE123&state=SECRETSTATE456")
    assert res.status_code in {302, 429}
    out = capfd.readouterr()
    everything = out.out + out.err + caplog.text
    assert "SECRETCODE123" not in everything and "SECRETSTATE456" not in everything


def test_request_line_loggers_are_quiet() -> None:
    for name in ("django.server", "uvicorn.access"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
