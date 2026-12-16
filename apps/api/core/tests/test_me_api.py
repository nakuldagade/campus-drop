import uuid
from datetime import timedelta

import pytest
from django.contrib.sessions.models import Session
from django.utils import timezone

from campus.models import Campus, Section
from core.hashing import hash_email, hash_user_id
from core.models import (
    AuditEvent,
    Consent,
    EmailOTP,
    IdempotencyRecord,
    Role,
    RoleName,
    User,
)
from core.services import audit
from core.testing import ApiClient

pytestmark = pytest.mark.django_db


def test_me_returns_contract_shape(signed_in: ApiClient, user: User) -> None:
    res = signed_in.get("/me")
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == str(user.id) and body["email"] == user.email
    assert body["display_name"] is None and body["section"] is None
    assert body["diet_preferences"] == [] and body["roles"] == []
    assert body["swiggy_connected"] is False and body["profile_complete"] is False
    assert body["created_at"].endswith("Z")
    assert res["Cache-Control"] == "no-store"


def test_patch_updates_profile_and_completes_it(signed_in: ApiClient, section: Section) -> None:
    res = signed_in.patch(
        "/me",
        {
            "display_name": "  Asha   K ",
            "section_id": str(section.id),
            "diet_preferences": ["jain", "high_protein"],
        },
    )
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["display_name"] == "Asha K"
    assert body["section"] == {
        "id": str(section.id),
        "code": "A1",
        "name": "Section A1",
        "campus_code": "DJSCE",
        "is_demo": False,
    }
    assert body["diet_preferences"] == ["jain", "high_protein"]
    assert body["profile_complete"] is True


def test_patch_absent_fields_unchanged_and_section_can_be_cleared(
    signed_in: ApiClient, section: Section
) -> None:
    signed_in.patch("/me", {"display_name": "Asha", "section_id": str(section.id)})
    body = signed_in.patch("/me", {"diet_preferences": ["veg"]}).json()
    assert body["display_name"] == "Asha" and body["section"]["code"] == "A1"
    body = signed_in.patch("/me", {"section_id": None}).json()
    assert body["section"] is None and body["profile_complete"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "x" * 61},
        {"display_name": "bad\x00name"},
        {"display_name": None},
        {"diet_preferences": ["veg", "jain"]},
        {"diet_preferences": ["veg", "veg"]},
        {"diet_preferences": ["keto"]},
        {"section_id": "not-a-uuid"},
        {"nickname": "x"},
        {"consents": {"essential": False}},
        {"consents": {"analytics": True, "essential": True}},
        {"consents": {}},
    ],
)
def test_patch_validation_errors(signed_in: ApiClient, payload: dict) -> None:
    res = signed_in.patch("/me", payload)
    assert res.status_code == 422, res.content
    assert res.json()["type"].endswith("validation-error")
    assert res.json()["errors"]


def test_patch_unknown_or_inactive_section_is_validation_error(
    signed_in: ApiClient, section: Section
) -> None:
    res = signed_in.patch("/me", {"section_id": str(uuid.uuid4())})
    assert res.status_code == 422 and res.json()["errors"][0]["loc"][-1] == "section_id"
    section.is_active = False
    section.save()
    assert signed_in.patch("/me", {"section_id": str(section.id)}).status_code == 422


def test_patch_diet_allows_one_base_plus_high_protein(signed_in: ApiClient) -> None:
    res = signed_in.patch("/me", {"diet_preferences": ["non_veg", "high_protein"]})
    assert res.status_code == 200


def test_analytics_consent_appends_only_on_change(signed_in: ApiClient, user: User) -> None:
    assert Consent.objects.filter(user=user).count() == 0  # force_login user has none yet
    r = signed_in.patch("/me", {"consents": {"analytics": False}})
    assert r.status_code == 200 and Consent.objects.filter(user=user).count() == 0
    r = signed_in.patch("/me", {"consents": {"analytics": True}})
    assert r.json()["consents"]["analytics"]["granted"] is True
    assert Consent.objects.filter(user=user, purpose="analytics").count() == 1
    signed_in.patch("/me", {"consents": {"analytics": True}})
    assert Consent.objects.filter(user=user, purpose="analytics").count() == 1
    r = signed_in.patch("/me", {"consents": {"analytics": False}})
    assert r.json()["consents"]["analytics"]["granted"] is False
    rows = Consent.objects.filter(user=user, purpose="analytics")
    assert rows.count() == 2 and rows.first().version


def test_patch_requires_csrf_and_session(signed_in: ApiClient) -> None:
    signed_in.csrf_token = None
    assert signed_in.patch("/me", {"display_name": "x"}).status_code == 403
    assert ApiClient().get("/me").status_code == 401


def test_roles_are_listed(signed_in: ApiClient, user: User) -> None:
    Role.objects.create(user=user, role=RoleName.MARSHAL)
    assert signed_in.get("/me").json()["roles"] == ["marshal"]


def test_export_contents_and_headers(signed_in: ApiClient, user: User, section: Section) -> None:
    signed_in.patch("/me", {"display_name": "Asha", "section_id": str(section.id)})
    signed_in.patch("/me", {"consents": {"analytics": True}})
    audit.record("auth.login", user=user)
    audit.record("auth.login", hashed_user="someone-else")
    res = signed_in.get("/me/export")
    assert res.status_code == 200
    assert res["Content-Type"] == "application/json"
    stamp = timezone.now().strftime("%Y%m%d")
    assert res["Content-Disposition"] == f'attachment; filename="campus-drop-export-{stamp}.json"'
    assert res["Cache-Control"] == "no-store"
    data = res.json()
    assert data["export_version"] == "1"
    assert data["user"]["email"] == user.email and data["user"]["display_name"] == "Asha"
    assert data["profile"]["section"]["code"] == "A1"
    assert [c["purpose"] for c in data["consents_history"]] == ["analytics"]
    assert len(data["audit_events"]) == 1 and data["audit_events"][0]["event"] == "auth.login"
    assert data["swiggy_connection"] is None
    assert "Swiggy app" in data["swiggy_data_note"]
    blob = res.content.decode().lower()
    assert "token" not in blob and "code_hash" not in blob


def test_export_excludes_old_audit_events(signed_in: ApiClient, user: User) -> None:
    ev = audit.record("auth.login", user=user)
    AuditEvent.objects.filter(pk=ev.pk).update(created_at=timezone.now() - timedelta(days=91))
    assert signed_in.get("/me/export").json()["audit_events"] == []


def test_export_rate_limit(signed_in: ApiClient) -> None:
    codes = [signed_in.get("/me/export").status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    res = signed_in.get("/me/export")
    assert int(res["Retry-After"]) > 0 and res.json()["type"].endswith("rate-limited")


def test_delete_me_cascades_everything(signed_in: ApiClient, user: User, section: Section) -> None:
    other = User.objects.create_user("other@svkmmumbai.onmicrosoft.com")
    Role.objects.create(user=user, role=RoleName.MARSHAL)
    Consent.objects.create(user=user, purpose="analytics", granted=True, version="v")
    IdempotencyRecord.objects.create(
        user=user,
        key="k",
        method="POST",
        path="/x",
        request_hash="0" * 64,
        expires_at=timezone.now() + timedelta(hours=1),
    )
    EmailOTP.objects.create(
        email_hash=hash_email(user.email),
        code_hash="c",
        ip_hash="i",
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    audit.record("auth.login", user=user)
    audit.record("auth.login", user=other)
    other_otp = EmailOTP.objects.create(
        email_hash=hash_email(other.email),
        code_hash="c",
        ip_hash="i",
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    res = signed_in.delete("/me")
    assert res.status_code == 204
    assert not User.objects.filter(pk=user.pk).exists()
    assert not Role.objects.exists() and not Consent.objects.exists()
    assert not IdempotencyRecord.objects.exists()
    assert list(EmailOTP.objects.all()) == [other_otp]
    assert not AuditEvent.objects.filter(hashed_user=hash_user_id(user.pk)).exists()
    assert AuditEvent.objects.filter(hashed_user=hash_user_id(other.pk)).count() == 1
    anon = AuditEvent.objects.get(event="account.delete")
    assert anon.hashed_user == ""
    assert not any(
        s.get_decoded().get("_auth_user_id") == str(user.pk) for s in Session.objects.all()
    )
    assert signed_in.get("/me").status_code == 401
    assert User.objects.filter(pk=other.pk).exists()


def test_delete_me_calls_swiggy_hook_and_survives_its_failure(
    signed_in: ApiClient, user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[User] = []

    async def failing(u: User) -> None:
        calls.append(u)
        raise RuntimeError("upstream down")

    import sys
    import types

    fake = types.ModuleType("swiggy.services")
    fake.revoke_for_user = failing  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "swiggy.services", fake)
    assert signed_in.delete("/me").status_code == 204
    assert [c.pk for c in calls] == [user.pk]
    assert not User.objects.filter(pk=user.pk).exists()


def test_delete_me_requires_csrf(signed_in: ApiClient, user: User) -> None:
    signed_in.csrf_token = None
    assert signed_in.delete("/me").status_code == 403
    assert User.objects.filter(pk=user.pk).exists()


def test_campus_sections_lists_active_only_sorted(signed_in: ApiClient, section: Section) -> None:
    other_campus = Campus.objects.create(code="AAA", name="Alpha")
    Section.objects.create(campus=other_campus, code="Z", name="Z")
    Section.objects.create(campus=section.campus, code="B", name="Hidden", is_active=False)
    res = signed_in.get("/campus/sections")
    assert res.status_code == 200
    sections = res.json()["sections"]
    assert [(s["campus"]["code"], s["code"]) for s in sections] == [("AAA", "Z"), ("DJSCE", "A1")]
    a1 = sections[1]
    assert a1["is_demo"] is False
    assert a1["break_slots"] == [{"weekday": 0, "start_time": "11:30", "end_time": "12:00"}]


def test_campus_sections_requires_auth(api: ApiClient) -> None:
    assert api.get("/campus/sections").status_code == 401


def test_login_tracks_session_key_and_delete_purges_only_that_users_sessions(
    signed_in: ApiClient, user: User
) -> None:
    from django.test import Client

    from core.models import UserSession

    other = User.objects.create_user("zz@svkmmumbai.onmicrosoft.com")
    other_client = Client()
    other_client.force_login(other)
    mine = list(UserSession.objects.filter(user=user).values_list("session_key", flat=True))
    assert len(mine) == 1 and Session.objects.filter(pk=mine[0]).exists()
    assert UserSession.objects.filter(user=other).count() == 1
    assert signed_in.delete("/me").status_code == 204
    assert not Session.objects.filter(pk=mine[0]).exists()
    assert not UserSession.objects.filter(user_id=user.pk).exists()
    assert UserSession.objects.filter(user=other).count() == 1
    assert other_client.get("/api/v1/me").status_code == 200
