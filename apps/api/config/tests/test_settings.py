from django.conf import settings


def test_mcp_mode_is_forced_to_fake() -> None:
    assert settings.MCP_MODE == "fake"


def test_test_database_name_is_safe() -> None:
    assert settings.DATABASES["default"]["TEST"]["NAME"].startswith("test_campusdrop_")
