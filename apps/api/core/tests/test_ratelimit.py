import pytest
from django.http import HttpRequest
from django.test import RequestFactory
from django.test.utils import override_settings

from core import ratelimit


def _req(xff: str | None, remote: str = "10.0.0.9") -> HttpRequest:
    extra = {"REMOTE_ADDR": remote}
    if xff is not None:
        extra["HTTP_X_FORWARDED_FOR"] = xff
    return RequestFactory().get("/", **extra)


@override_settings(TRUSTED_PROXY_COUNT=1)
def test_xff_rightmost_hop_honoured_with_one_proxy() -> None:
    assert ratelimit.client_ip(_req("203.0.113.7")) == "203.0.113.7"


@override_settings(TRUSTED_PROXY_COUNT=1)
def test_left_most_spoofed_entries_ignored() -> None:
    assert ratelimit.client_ip(_req("1.1.1.1, 2.2.2.2, 203.0.113.7")) == "203.0.113.7"


@override_settings(TRUSTED_PROXY_COUNT=2)
def test_two_proxies_pick_second_from_right() -> None:
    req = _req("6.6.6.6, 203.0.113.7, 10.1.1.1")
    assert ratelimit.client_ip(req) == "203.0.113.7"


@override_settings(TRUSTED_PROXY_COUNT=0)
def test_spoofed_xff_ignored_without_trusted_proxy() -> None:
    assert ratelimit.client_ip(_req("6.6.6.6")) == "10.0.0.9"


@pytest.mark.parametrize("xff", [None, "", "not-an-ip", "9.9.9.9"])
@override_settings(TRUSTED_PROXY_COUNT=2)
def test_missing_short_or_malformed_xff_falls_back_to_remote(xff: str | None) -> None:
    assert ratelimit.client_ip(_req(xff)) == "10.0.0.9"


def test_missing_remote_addr_uses_sentinel() -> None:
    req = RequestFactory().get("/")
    req.META.pop("REMOTE_ADDR", None)
    assert ratelimit.client_ip(req) == "0.0.0.0"  # noqa: S104


def test_django_ratelimit_uses_same_function(settings: object) -> None:
    from django.conf import settings as s

    assert s.RATELIMIT_IP_META_KEY == "core.ratelimit.client_ip"
