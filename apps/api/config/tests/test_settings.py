import pytest
from django.conf import settings


def test_mcp_mode_is_forced_to_fake() -> None:
    assert settings.MCP_MODE == "fake"


def test_test_database_name_is_safe() -> None:
    assert settings.DATABASES["default"]["TEST"]["NAME"].startswith("test_campusdrop_")


def test_admin_and_openapi_are_off_outside_debug() -> None:
    from django.urls import NoReverseMatch, reverse

    from config.api import api

    assert api.openapi_url is None
    if not settings.ADMIN_ENABLED:
        with pytest.raises(NoReverseMatch):
            reverse("admin:index")
