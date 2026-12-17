"""Eval fixtures: the real fake MCP server and a Swiggy-connected test user (swiggy tests)."""

from swiggy.tests.conftest import (  # noqa: F401 - re-exported pytest fixtures
    _run_sync_mode,
    connected_user,
    fake,
    fake_server,
    make_user,
    swiggy_settings,
)
