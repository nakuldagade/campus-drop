"""Ninja schemas for the core API (contract: docs/api-contract-m0.md)."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from ninja import Schema
from pydantic import ConfigDict, Field, field_validator

from core.services.emails import is_valid_email, normalize_email

DietPreferenceName = Literal["veg", "jain", "eggetarian", "non_veg", "high_protein"]
RoleNameLiteral = Literal["marshal", "admin", "volunteer"]
_BASE_DIETS = {"veg", "jain", "eggetarian", "non_veg"}


class StrictIn(Schema):
    model_config = ConfigDict(extra="forbid")


class ProblemOut(Schema):
    type: str
    title: str
    status: int
    detail: str
    correlation_id: str
    errors: list[dict[str, object]] | None = None
    retry_after_seconds: int | None = None
    report_id: str | None = None


class CsrfOut(Schema):
    csrf_token: str


class SectionSummaryOut(Schema):
    id: UUID
    code: str
    name: str
    campus_code: str
    is_demo: bool


class ConsentStateOut(Schema):
    granted: bool
    version: str
    updated_at: datetime


class ConsentsOut(Schema):
    essential: ConsentStateOut
    analytics: ConsentStateOut


class MeOut(Schema):
    id: UUID
    email: str
    display_name: str | None
    section: SectionSummaryOut | None
    diet_preferences: list[DietPreferenceName]
    roles: list[RoleNameLiteral]
    consents: ConsentsOut
    swiggy_connected: bool
    profile_complete: bool
    created_at: datetime


class EmailStartIn(StrictIn):
    email: str

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Enter a valid email address.")
        email = normalize_email(value)
        if not is_valid_email(email):
            raise ValueError("Enter a valid email address.")
        return email


class EmailStartOut(Schema):
    status: Literal["sent"]
    expires_in_seconds: int
    resend_after_seconds: int


class EmailVerifyIn(EmailStartIn):
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class EmailVerifyOut(Schema):
    me: MeOut
    csrf_token: str


class ConsentsIn(StrictIn):
    analytics: bool


class MeUpdateIn(StrictIn):
    """All fields optional; an absent field is unchanged (use model_fields_set)."""

    display_name: str = ""
    section_id: UUID | None = None
    diet_preferences: list[DietPreferenceName] = Field(default_factory=list)
    consents: ConsentsIn | None = None

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str) -> str:
        name = value.strip()
        if not 1 <= len(name) <= 60:
            raise ValueError("Display name must be 1 to 60 characters.")
        if any(unicodedata.category(ch).startswith("C") for ch in name):
            raise ValueError("Display name cannot contain control characters.")
        return re.sub(r"\s+", " ", name)

    @field_validator("diet_preferences")
    @classmethod
    def _diets(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate diet preferences.")
        if len(_BASE_DIETS.intersection(value)) > 1:
            raise ValueError("Choose at most one of veg, jain, eggetarian, non_veg.")
        return value


class ExportUser(Schema):
    id: UUID
    email: str
    display_name: str | None
    created_at: datetime
    last_login: datetime | None


class ExportProfile(Schema):
    section: SectionSummaryOut | None
    diet_preferences: list[DietPreferenceName]


class ExportConsent(Schema):
    purpose: Literal["essential", "analytics"]
    granted: bool
    version: str
    created_at: datetime


class ExportSwiggyConnection(Schema):
    connected: bool
    connected_at: datetime | None
    expires_at: datetime | None
    scope: str | None
    revoked_at: datetime | None


class ExportAuditEvent(Schema):
    correlation_id: UUID
    event: str
    server: str | None
    tool: str | None
    status: Literal["ok", "error"]
    duration_ms: int
    created_at: datetime


class ExportRoom(Schema):
    code: str
    restaurant_name: str
    status: str
    is_host: bool
    drop_date: str


class ExportRoomLine(Schema):
    room_code: str
    name: str
    quantity: int
    unit_price_paise: int


class ExportRoomOrder(Schema):
    room_code: str
    status: str
    to_pay_paise: int
    placed_at: datetime | None
    handed_over_at: datetime | None


class ExportSplitShare(Schema):
    room_code: str
    amount_due_paise: int
    status: str


class ExportHostVpa(Schema):
    room_code: str
    vpa: str


class ExportDrop(Schema):
    rooms: list[ExportRoom]
    lines: list[ExportRoomLine]
    orders: list[ExportRoomOrder]
    split_entries: list[ExportSplitShare]
    host_vpas: list[ExportHostVpa]


class ExportCopilotItem(Schema):
    day: date
    slot: str
    name: str
    restaurant: str
    price_paise: int


class ExportCopilotPlan(Schema):
    week_start: date
    status: str
    budget_paise: int
    total_paise: int
    created_at: datetime
    items: list[ExportCopilotItem]


class ExportCopilotMessage(Schema):
    role: str
    content: str
    created_at: datetime


class ExportCopilot(Schema):
    plans: list[ExportCopilotPlan]
    messages: list[ExportCopilotMessage]


class ExportFestPass(Schema):
    event_slug: str
    short_code: str
    issued_at: datetime
    checked_in_at: datetime | None
    revoked_at: datetime | None


class ExportFestPreorder(Schema):
    vendor: str
    status: str
    total_paise: int
    created_at: datetime
    collected_at: datetime | None
    items: list[str]


class ExportDineoutBooking(Schema):
    restaurant_name: str
    status: str
    date: date
    display_time: str
    guest_count: int
    created_at: datetime


class ExportScenesOrder(Schema):
    event_title: str
    status: str
    show_time_ist: str
    guest_count: int
    amount_paise: int
    created_at: datetime


class ExportFest(Schema):
    passes: list[ExportFestPass]
    preorders: list[ExportFestPreorder]
    dineout_bookings: list[ExportDineoutBooking]
    scenes_orders: list[ExportScenesOrder]


class ExportOut(Schema):
    export_version: Literal["1"]
    generated_at: datetime
    user: ExportUser
    profile: ExportProfile
    roles: list[RoleNameLiteral]
    consents_history: list[ExportConsent]
    swiggy_connection: ExportSwiggyConnection | None
    audit_events: list[ExportAuditEvent]
    drop: ExportDrop | None = None
    copilot: ExportCopilot | None = None
    fest: ExportFest | None = None
    swiggy_data_note: str


class HealthOut(Schema):
    status: str


class ReadyChecks(Schema):
    database: Literal["ok", "fail"]
    mcp_base: Literal["ok", "fail"]


class ReadyProvider(Schema):
    name: str
    status: Literal["ok", "error", "unknown"]
    reason: str | None = None  # a fixed code such as http_404 or timeout, never content
    at: datetime | None = None


class ReadyCopilot(Schema):
    """Copilot never fails readiness (it falls back to templates); this says why it might be."""

    status: Literal["ok", "degraded", "unconfigured", "unknown", "disabled"]
    providers: list[ReadyProvider]


class ReadyOut(Schema):
    status: Literal["ready", "not_ready"]
    mcp_mode: Literal["fake", "live"]
    checks: ReadyChecks
    copilot: ReadyCopilot
