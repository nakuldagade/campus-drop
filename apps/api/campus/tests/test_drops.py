"""ADR 0013: windows, merge, phase and the campus/today + drops/{id} API (freezegun)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest
from freezegun import freeze_time

from campus.models import BreakSlot, DropWindow, PickupPoint, Section
from campus.services import drops
from campus.services.drops import MergeRefused
from core.testing import ApiClient
from drop.models import GroupRoom, RoomStatus
from drop.tests import factories as f

MON = date(2026, 12, 21)  # a Monday


def utc(h: int, m: int) -> datetime:
    return datetime(2026, 12, 21, h, m, tzinfo=UTC)


@pytest.fixture
def world(db: None):
    campus, point = f.make_campus()
    a = f.make_section(campus, "A1", "11:30")
    b = f.make_section(campus, "B1", "11:30")
    c = f.make_section(campus, "C1", "12:00")
    return campus, point, a, b, c


def test_one_window_per_distinct_start_and_shared(world) -> None:
    campus, _, a, b, c = world
    windows = drops.ensure_windows(campus, MON)
    assert [w.break_start.strftime("%H:%M") for w in windows] == ["11:30", "12:00"]
    first = windows[0]
    # target = start + 5 min (11:35 IST = 06:05 UTC), cutoff = target - 35 min (11:00 IST)
    assert first.delivery_target == utc(6, 5)
    assert first.cutoff_at == utc(5, 30)
    assert set(first.sections.all()) == {a, b}
    assert set(windows[1].sections.all()) == {c}


def test_ensure_windows_is_idempotent(world) -> None:
    campus, *_ = world
    drops.ensure_windows(campus, MON)
    drops.ensure_windows(campus, MON)
    assert DropWindow.objects.filter(campus=campus, date=MON).count() == 2


def _later_point_sorting_first(campus) -> PickupPoint:
    """Like the Fest seed: a second ACTIVE point, created later, whose name sorts before Gate 1's."""
    point = PickupPoint.objects.get(campus=campus, name="Gate 1 pickup")
    return PickupPoint.objects.create(campus=campus, gate=point.gate, name="Fest food court")


def test_a_later_active_point_does_not_take_over_or_double_the_windows(world) -> None:
    campus, point, *_ = world
    fest = _later_point_sorting_first(campus)
    assert fest.name < point.name  # the old by-name choice would have picked it
    windows = drops.ensure_windows(campus, MON)
    assert drops.active_pickup_point(campus) == point
    assert [w.break_start.strftime("%H:%M") for w in windows] == ["11:30", "12:00"]
    assert {w.pickup_point for w in windows} == {point}


def test_windows_made_before_a_second_point_appears_are_reused(world) -> None:
    campus, point, *_ = world
    drops.ensure_windows(campus, MON)  # made on Gate 1 while it was the only point
    _later_point_sorting_first(campus)
    again = drops.ensure_windows(campus, MON)
    assert len(again) == 2
    assert DropWindow.objects.filter(campus=campus, date=MON).count() == 2
    assert {w.pickup_point for w in again} == {point}


def test_an_existing_window_on_another_point_is_reused_not_duplicated(world) -> None:
    campus, *_ = world
    fest = _later_point_sorting_first(campus)
    # a window that already exists on the other point (older data) is kept as the one window
    target, cutoff = drops.targets_for(campus, MON, datetime(2026, 12, 21, 11, 30).time())
    DropWindow.objects.create(
        campus=campus, pickup_point=fest, date=MON, break_start=datetime(2026, 12, 21, 11, 30).time(),
        delivery_target=target, cutoff_at=cutoff,
    )  # fmt: skip
    windows = drops.ensure_windows(campus, MON)
    starts = [w.break_start.strftime("%H:%M") for w in windows]
    assert starts == ["11:30", "12:00"]  # 11:30 not doubled


def test_no_windows_on_days_without_breaks(world) -> None:
    campus, *_ = world
    assert drops.ensure_windows(campus, date(2026, 12, 22)) == []


def test_phase_boundaries(world) -> None:
    campus, *_ = world
    w = drops.ensure_windows(campus, MON)[0]
    assert drops.phase(w, utc(5, 29)) == "open"
    assert drops.phase(w, utc(5, 30)) == "locked"  # cut-off is inclusive of locked
    assert drops.phase(w, utc(6, 4)) == "locked"
    assert drops.phase(w, utc(6, 5)) == "delivering"
    assert drops.phase(w, utc(7, 4)) == "delivering"
    assert drops.phase(w, utc(7, 5)) == "closed"
    w.status = "cancelled"
    assert drops.phase(w, utc(5, 0)) == "cancelled"


def test_merge_sets_latest_start_plus_five_and_moves_draft_rooms(world) -> None:
    campus, _, a, _, c = world
    w1, w2 = drops.ensure_windows(campus, MON)
    host = f.make_user(a)
    room, _ = f.make_room(w2, host)
    with freeze_time(utc(4, 0)):
        target = drops.merge_windows([w1, w2])
    assert target.pk == w1.pk
    assert target.delivery_target == utc(6, 35)  # 12:00 + 5 min IST
    assert target.cutoff_at == utc(6, 0)
    w2.refresh_from_db()
    assert w2.merged_into_id == w1.pk
    assert GroupRoom.objects.get(pk=room.pk).drop_id == w1.pk
    assert set(target.sections.all()) == {a, c, *Section.objects.filter(code="B1")}
    # Lookups follow merged_into; the section of the merged window lands in the target.
    assert drops.my_drop(c, MON).pk == w1.pk
    assert [w.pk for w in drops.ensure_windows(campus, MON)] == [w1.pk]


def test_merge_refusals(world) -> None:
    campus, _, a, *_ = world
    w1, w2 = drops.ensure_windows(campus, MON)
    with freeze_time(utc(5, 45)), pytest.raises(MergeRefused, match="cut-off"):
        drops.merge_windows([w1, w2])
    with freeze_time(utc(4, 0)):
        with pytest.raises(MergeRefused, match="at least two"):
            drops.merge_windows([w1])
        room, _ = f.make_room(w2, f.make_user(a), status=RoomStatus.LOCKED)
        with pytest.raises(MergeRefused, match="past DRAFT"):
            drops.merge_windows([w1, w2])
        GroupRoom.objects.filter(pk=room.pk).delete()
        BreakSlot.objects.create(section=a, weekday=0, start_time="13:00", end_time="13:30")
        far = [w for w in drops.ensure_windows(campus, MON) if w.break_start.hour == 13][0]
        with pytest.raises(MergeRefused, match="30 minutes"):
            drops.merge_windows([w1, far])


def test_auto_merge_gap(world) -> None:
    campus, *_ = world
    campus.auto_merge_gap_minutes = 30
    campus.save()
    # Frozen like the other cut-off tests: MON is a fixed date, so on the day itself (or later) the
    # real clock is past the cut-off and the windows are no longer merged.
    with freeze_time(utc(4, 0)):
        windows = drops.ensure_windows(campus, MON)
    assert len(windows) == 1
    assert windows[0].delivery_target == utc(6, 35)


def test_summary_counts_and_batching_label(world) -> None:
    campus, _, a, *_ = world
    w = drops.ensure_windows(campus, MON)[0]
    f.make_room(w, f.make_user(a))
    placed_host = f.make_user(a)
    GroupRoom.objects.create(
        drop=w,
        host=placed_host,
        restaurant_id="r",
        restaurant_name="R",
        address_id="a",
        invite_code="ABCDEF",
        status="PLACED",
        locked_at=utc(5, 0),
        cart_replace_ack_at=utc(5, 0),
    )
    s = drops.summary(w, utc(4, 0))
    assert (s["open_room_count"], s["placed_order_count"]) == (1, 1)
    assert s["batching"] == {"available": False, "label": "Requires Swiggy dispatch integration"}
    assert s["pickup_point"]["gate_number"] == 1


# ------------------------------------------------------------------------------------- API
def login(user) -> ApiClient:
    return ApiClient().login(user)


def test_today_api(world) -> None:
    _, _, a, *_ = world
    user = f.make_user(a)
    with freeze_time(utc(4, 0)):
        res = login(user).get("/campus/today")
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["date"] == "2026-12-21"
    assert body["campus"]["code"] == "DJSCE"
    assert body["my_drop"]["break_start"] == "11:30"
    assert body["my_drop"]["phase"] == "open"
    assert [d["break_start"] for d in body["drops"]] == ["11:30", "12:00"]
    assert body["has_breaks_today"] is True


def test_today_without_section(db: None) -> None:
    res = login(f.make_user(None)).get("/campus/today")
    body = res.json()
    assert (body["campus"], body["my_drop"], body["drops"]) == (None, None, [])


def test_today_requires_auth(db: None) -> None:
    assert ApiClient().get("/campus/today").status_code == 401


def test_drop_get_and_other_campus(world) -> None:
    campus, _, a, *_ = world
    w = drops.ensure_windows(campus, MON)[0]
    user = f.make_user(a)
    host = f.make_user(a)
    GroupRoom.objects.create(
        drop=w,
        host=host,
        restaurant_id="r",
        restaurant_name="Fixture Bistro",
        address_id="a",
        invite_code="ABCDEF",
        status="PLACED",
        locked_at=utc(5, 0),
        cart_replace_ack_at=utc(5, 0),
    )
    GroupRoom.objects.create(
        drop=w,
        host=f.make_user(a),
        restaurant_id="r",
        restaurant_name="Draft Place",
        address_id="a",
        invite_code="ABCDEG",
        cart_replace_ack_at=utc(5, 0),
    )
    res = login(user).get(f"/drops/{w.pk}")
    assert res.status_code == 200
    manifest = res.json()["manifest"]
    assert len(manifest) == 1  # DRAFT rooms are not in the manifest
    assert manifest[0]["restaurant_name"] == "Fixture Bistro"
    assert len(manifest[0]["short_ref"]) == 4
    assert host.display_name not in res.content.decode()
    other_campus, _ = f.make_campus("OTHER")
    outsider = f.make_user(f.make_section(other_campus, "Z1"))
    assert login(outsider).get(f"/drops/{w.pk}").status_code == 404
    assert login(f.make_user(None)).get(f"/drops/{w.pk}").status_code == 404


def test_generate_drops_command(world) -> None:
    from django.core.management import call_command

    campus, *_ = world
    with freeze_time(utc(4, 0)):
        call_command("generate_drops", "--days", "3")
    assert DropWindow.objects.filter(campus=campus, date=MON).count() == 2


def test_admin_merge_action(world, monkeypatch: pytest.MonkeyPatch) -> None:
    from django.contrib.admin.sites import site
    from django.test import RequestFactory

    campus = world[0]
    w1, w2 = drops.ensure_windows(campus, MON)
    model_admin: Any = site._registry[DropWindow]
    messages_sent: list[str] = []

    def record(request: object, msg: str, level: int | None = None) -> None:
        messages_sent.append(str(msg))

    monkeypatch.setattr(model_admin, "message_user", record)
    with freeze_time(utc(4, 0)):
        model_admin.merge_selected(
            RequestFactory().post("/"), DropWindow.objects.filter(pk__in=[w1.pk, w2.pk])
        )
    assert messages_sent and messages_sent[0].startswith("Merged")


@pytest.fixture
def two_slot_section(world) -> tuple[Any, Section]:
    campus, *_ = world
    section = f.make_section(campus, "D1", "11:30")
    f.make_section(campus, "D1", "13:30")  # a second break slot on the same section and day
    drops.ensure_windows(campus, MON)
    return campus, section


def _hhmm(window: DropWindow | None) -> str | None:
    return window.break_start.strftime("%H:%M") if window else None


def test_my_drop_prefers_earliest_open_slot(two_slot_section) -> None:
    _, section = two_slot_section
    assert _hhmm(drops.my_drop(section, MON, utc(4, 0))) == "11:30"  # both open: earliest


def test_my_drop_skips_a_slot_past_its_cutoff(two_slot_section) -> None:
    """The reported bug: 11:30 closed to orders (cut-off 11:00 IST) while 13:30 is still open."""
    _, section = two_slot_section
    assert _hhmm(drops.my_drop(section, MON, utc(5, 45))) == "13:30"


def test_my_drop_keeps_an_in_progress_drop_when_none_is_open(two_slot_section) -> None:
    _, section = two_slot_section
    # 13:30 is past its cut-off (13:00 IST = 07:30 UTC) but not yet delivered; 11:30 is done.
    assert _hhmm(drops.my_drop(section, MON, utc(7, 45))) == "13:30"


def test_my_drop_falls_back_to_the_latest_when_all_are_over(two_slot_section) -> None:
    _, section = two_slot_section
    assert _hhmm(drops.my_drop(section, MON, utc(15, 0))) == "13:30"


def test_my_drop_single_slot_unchanged_even_when_closed(world) -> None:
    campus, _, a, *_ = world
    drops.ensure_windows(campus, MON)
    assert _hhmm(drops.my_drop(a, MON, utc(5, 45))) == "11:30"
    assert _hhmm(drops.my_drop(a, MON, utc(15, 0))) == "11:30"
    assert drops.my_drop(None, MON, utc(4, 0)) is None


def test_today_view_uses_the_open_slot(two_slot_section, db: None) -> None:
    from campus.services import today

    _, section = two_slot_section
    user = f.make_user(section)
    with freeze_time(utc(5, 45)):  # Monday 11:15 IST: 11:30 is closed to orders, 13:30 is open
        body = today.today_view(user)
    assert body["my_drop"]["break_start"] == "13:30"
    assert body["my_drop"]["phase"] == "open"
