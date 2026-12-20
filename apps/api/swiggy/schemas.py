"""Ninja schemas for the swiggy endpoints (docs/api-contract-m0.md §3, endpoints 9-13)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from ninja import Schema

ServerName = Literal["food", "im", "dineout", "scenes"]


class ConnectOut(Schema):
    authorize_url: str
    expires_at: datetime


class StatusOut(Schema):
    connected: bool
    connected_at: datetime | None
    expires_at: datetime | None
    scope: str | None


class DisconnectOut(Schema):
    connected: Literal[False] = False
    upstream_revoked: bool


class DevToolOut(Schema):
    name: str
    title: str | None
    description: str | None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    annotations: dict[str, Any] | None


class DevServerError(Schema):
    type: str
    title: str


class DevServerOut(Schema):
    server: ServerName
    status: Literal["ok", "error"]
    cached: bool
    fetched_at: datetime | None
    tool_count: int
    tools: list[DevToolOut]
    error: DevServerError | None


class DevCallOut(Schema):
    seq: int
    at: datetime
    server: ServerName
    tool: str
    status: Literal["ok", "error"]
    duration_ms: int
    attempts: int
    error_class: str | None = None


class DevCallsOut(Schema):
    """DEV ONLY. The signed-in user's recent Swiggy calls; never arguments or results."""

    mode: Literal["fake", "live"]
    calls: list[DevCallOut]
    last_seq: int


class DevToolsOut(Schema):
    mode: Literal["fake", "live"]
    generated_at: datetime
    servers: list[DevServerOut]
