import threading

import pytest
from django.db import connection

from fest.models import FestPass
from fest.services import passes
from fest.tests.conftest import World, build_world, problem

URL = "/fest/events/trinity-test"


def test_event_page_shows_schedule_registration_and_keys(world: World) -> None:
    body = world.api.get(URL).json()
    assert [s["title"] for s in body["schedule"]] == ["Opening"]
    assert body["registration"]["open"] is True
    assert body["my_pass"] is None
    assert body["verify_keys"][0]["kid"] == "test1"
    assert body["scenes_listing"]["label"] == "Needs Swiggy integration"
    assert problem(world.api.get("/fest/events/nope")) == "event-not-found"


def test_register_is_idempotent(world: World) -> None:
    first = world.api.post(f"{URL}/pass")
    second = world.api.post(f"{URL}/pass")
    assert (first.status_code, second.status_code) == (201, 200), first.content
    assert first.json() == second.json()
    assert FestPass.objects.count() == 1
    world.event.refresh_from_db()
    assert world.event.passes_issued == 1
    assert world.api.get("/fest/passes/me").json()["passes"][0]["id"] == first.json()["id"]
    assert world.api.get(URL).json()["my_pass"]["short_code"] == first.json()["short_code"]


def test_capacity_window_and_profile(world: World) -> None:
    world.event.pass_capacity = 1
    world.event.save()
    assert world.api.post(f"{URL}/pass").status_code == 201
    user, api = world.student("ben")
    assert problem(api.post(f"{URL}/pass")) == "passes-exhausted"
    world.event.registration_closes_at = world.event.registration_opens_at.replace(microsecond=0)
    world.event.registration_opens_at = world.event.registration_closes_at.replace(year=2000)
    world.event.save(update_fields=["registration_opens_at", "registration_closes_at"])
    assert problem(api.post(f"{URL}/pass")) == "registration-closed"
    user.display_name = ""
    user.save(update_fields=["display_name"])
    assert problem(api.post(f"{URL}/pass")) == "profile-incomplete"


@pytest.mark.django_db(transaction=True)
def test_parallel_registration_creates_one_pass_and_respects_capacity() -> None:
    world = build_world()
    world.event.pass_capacity = 1
    world.event.save()
    other, _ = world.student("ben")
    results: list[str] = []

    def attempt(user) -> None:
        try:
            results.append(str(passes.register(user, "trinity-test")[0]))
        except Exception as exc:  # the loser of the capacity race
            results.append(type(exc).__name__)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt, args=(u,)) for u in (world.user, world.user, other)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert FestPass.objects.count() == 1
    assert results.count("201") == 1
