"""ADR 0010: one writer for status, a table-driven check of every (from, to) pair."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from drop.errors import RoomStateConflict
from drop.models import GroupRoom, RoomStatus, RoomStatusEvent
from drop.services import state
from drop.tests import factories as f

ALL = list(RoomStatus.values)

# Independent copy of the ADR 0010 table.
EXPECTED: dict[str, set[str]] = {
    "DRAFT": {"LOCKED", "CANCELLED"},
    "LOCKED": {"SYNCED", "CANCELLED"},
    "SYNCED": {"SYNCED", "AWAITING_CONFIRM", "LOCKED", "CANCELLED"},
    "AWAITING_CONFIRM": {"PLACING", "SYNCED", "LOCKED", "CANCELLED"},
    "PLACING": {"PLACED", "PENDING_PAYMENT", "FAILED", "CART_CHANGED", "SYNCED"},
    "PENDING_PAYMENT": {"PLACED", "FAILED", "CANCELLED", "CART_CHANGED"},
    "PLACED": {"TRACKING", "AT_POINT", "HANDED_OVER", "CANCELLED"},
    "TRACKING": {"AT_POINT", "HANDED_OVER", "CANCELLED"},
    "AT_POINT": {"HANDED_OVER"},
    "CART_CHANGED": {"SYNCED", "LOCKED", "CANCELLED"},
    "FAILED": {"SYNCED", "LOCKED", "CANCELLED"},
    "HANDED_OVER": set(),
    "CANCELLED": set(),
}


def test_table_matches_adr() -> None:
    assert set(EXPECTED) == set(ALL)
    for src in ALL:
        assert {t for t in ALL if state.is_allowed(src, t)} == EXPECTED[src], src


@pytest.mark.django_db
def test_every_pair_allowed_or_rejected() -> None:
    campus, point = f.make_campus()
    drop = f.make_drop(campus, point)
    for src in ALL:
        host = f.make_user(f.make_section(campus))
        room, _ = f.make_room(
            drop,
            host,
            status=RoomStatus.CANCELLED if src == "CANCELLED" else src,
            synced_to_pay_paise=50000,
            locked_at=None if src in {"DRAFT", "CANCELLED"} else drop.cutoff_at,
        )
        for dst in ALL:
            GroupRoom.objects.filter(pk=room.pk).update(status=src, version=1)
            # Free the partial uniques that tie a host to one cart holder.
            if dst in EXPECTED[src]:
                result = state.transition(room.pk, to=dst, expected_from={src}, actor="system")
                assert result.status == dst
                assert result.version == 2
            else:
                with pytest.raises(RoomStateConflict) as err:
                    state.transition(room.pk, to=dst, expected_from={src}, actor="system")
                assert err.value.extra["current_status"] == src


@pytest.mark.django_db
def test_expected_from_mismatch_and_events() -> None:
    campus, point = f.make_campus()
    drop = f.make_drop(campus, point)
    room, _ = f.make_room(drop, f.make_user(f.make_section(campus)))
    with pytest.raises(RoomStateConflict):
        state.transition(room.pk, to="LOCKED", expected_from={"SYNCED"}, actor="host")
    out = state.transition(room.pk, to="LOCKED", expected_from={"DRAFT"}, actor="host")
    assert out.locked_at is not None
    ev = RoomStatusEvent.objects.get(room=room)
    assert (ev.from_status, ev.to_status, ev.actor) == ("DRAFT", "LOCKED", "host")


@pytest.mark.django_db
def test_self_loop_bumps_version_without_event() -> None:
    campus, point = f.make_campus()
    drop = f.make_drop(campus, point)
    room, _ = f.make_room(drop, f.make_user(f.make_section(campus)), status="SYNCED")
    state.transition(room.pk, to="SYNCED", expected_from={"SYNCED"}, actor="host")
    assert GroupRoom.objects.get(pk=room.pk).version == 2
    assert not RoomStatusEvent.objects.filter(room=room).exists()


@pytest.mark.django_db
def test_mutate_room_checks_status() -> None:
    campus, point = f.make_campus()
    drop = f.make_drop(campus, point)
    room, _ = f.make_room(drop, f.make_user(f.make_section(campus)))

    def touch(r: GroupRoom) -> None:
        r.coupon_code = "X"

    out = state.mutate_room(room.pk, expected_from={"DRAFT"}, mutate=touch)
    assert (out.version, out.coupon_code) == (2, "X")
    with pytest.raises(RoomStateConflict):
        state.mutate_room(room.pk, expected_from={"LOCKED"}, mutate=touch)


@pytest.mark.django_db
def test_mutate_failure_rolls_back() -> None:
    campus, point = f.make_campus()
    drop = f.make_drop(campus, point)
    room, _ = f.make_room(drop, f.make_user(f.make_section(campus)))

    def boom(r: GroupRoom) -> None:
        raise RuntimeError

    with pytest.raises(RuntimeError):
        state.transition(room.pk, to="LOCKED", expected_from={"DRAFT"}, actor="host", mutate=boom)
    fresh = GroupRoom.objects.get(pk=room.pk)
    assert (fresh.status, fresh.version) == ("DRAFT", 1)
    assert not RoomStatusEvent.objects.filter(room=room).exists()


def test_status_is_assigned_only_in_state_module() -> None:
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"\.status\s*=(?!=)")
    offenders = []
    for path in root.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(("tests/", "migrations/")) or rel == "services/state.py":
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and "order" not in line.lower().split(".status")[0][-12:]:
                offenders.append(f"{rel}:{lineno}: {line.strip()}")
    assert not offenders, offenders
