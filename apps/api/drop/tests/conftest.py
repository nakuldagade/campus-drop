"""Drop test fixtures: a small campus world wired to the real fake MCP server."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from campus.models import Campus, DropWindow, PickupPoint, Section
from core.models import Role, RoleName, User
from core.testing import ApiClient
from drop import gateway
from drop.services import placement
from drop.tests.factories import make_campus, make_drop, make_section, make_user
from swiggy.tests.conftest import (  # noqa: F401 - fixtures
    Fake,
    _run_sync_mode,
    connect,
    fake,
    fake_server,
    swiggy_settings,
)

ADDRESS = "addr-fixture-campus-gate1"
RESTAURANT = "rest-fx-biryani"
VEG = "item-fx-veg-biryani"  # Rs 199
PANEER = "item-fx-paneer-tikka"  # Rs 219
GULAB = "item-fx-gulab"  # Rs 79


@dataclass
class World:
    campus: Campus
    point: PickupPoint
    section: Section
    drop: DropWindow
    host: User
    member: User
    host_api: ApiClient
    member_api: ApiClient
    fake: Fake

    def create_room(self, **body: Any) -> dict[str, Any]:
        response = self.host_api.post(
            "/rooms",
            {
                "drop_id": str(self.drop.pk),
                "restaurant_id": RESTAURANT,
                "address_id": ADDRESS,
                "replace_swiggy_cart_ack": True,
                **body,
            },
            **{"Idempotency-Key": f"create-{len(body)}-{id(body)}"},
        )
        assert response.status_code == 201, response.content
        result: dict[str, Any] = response.json()
        return result

    def put_lines(
        self, api: ApiClient, code: str, member_id: str, lines: list[tuple[str, int]], version: int
    ) -> Any:
        return api.http.put(
            f"/api/v1/rooms/{code}/lines",
            data={
                "member_id": member_id,
                "lines": [{"menu_item_id": i, "quantity": q} for i, q in lines],
            },
            content_type="application/json",
            headers={"If-Match": str(version), "X-CSRFToken": api.csrf_token or ""},
        )

    def room_with_lines(self) -> dict[str, Any]:
        """Host and member joined, each with one item. Returns the latest RoomState."""
        room = self.create_room()
        code = room["code"]
        response = self.put_lines(
            self.host_api, code, room["me"]["member_id"], [(VEG, 1)], room["version"]
        )
        assert response.status_code == 200, response.content
        response = self.member_api.post(f"/rooms/{code}/join")
        assert response.status_code == 200, response.content
        joined = response.json()
        response = self.put_lines(
            self.member_api, code, joined["me"]["member_id"], [(PANEER, 1)], joined["version"]
        )
        assert response.status_code == 200, response.content
        result: dict[str, Any] = response.json()
        return result

    def synced_room(self) -> dict[str, Any]:
        room = self.room_with_lines()
        code = room["code"]
        assert self.host_api.post(f"/rooms/{code}/lock").status_code == 200
        response = self.host_api.post(f"/rooms/{code}/sync", {"replace_swiggy_cart_ack": True})
        assert response.status_code == 200, response.content
        result: dict[str, Any] = response.json()
        return result

    def confirm(self, state: dict[str, Any], method: str = "COD") -> Any:
        return self.host_api.post(
            f"/rooms/{state['code']}/confirmation",
            {
                "payment_method": method,
                "expected_to_pay_paise": state["synced_cart"]["pricing"]["to_pay_paise"],
                "expected_version": state["version"],
            },
        )

    def place(self, code: str, token: str, key: str = "place-1") -> Any:
        return self.host_api.post(
            f"/rooms/{code}/place", {"confirmation_token": token}, **{"Idempotency-Key": key}
        )

    def placed(self, method: str = "COD") -> tuple[dict[str, Any], dict[str, Any]]:
        """(synced state, PlaceOut) after confirming and placing."""
        state = self.synced_room()
        confirmation = self.confirm(state, method)
        assert confirmation.status_code == 201, confirmation.content
        response = self.place(state["code"], confirmation.json()["confirmation_token"])
        assert response.status_code in {201, 202}, response.content
        return state, response.json()


@pytest.fixture(autouse=True)
def placement_sleeps(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(placement, "sleep", fake_sleep)
    yield slept
    gateway.set_factory(None)


@pytest.fixture
def world(fake: Fake, db: None) -> World:  # noqa: F811
    campus, point = make_campus()
    section = make_section(campus)
    drop = make_drop(campus, point, sections=[section])
    host = make_user(section, "Host Student")
    member = make_user(section, "Member Student")
    connect(host)
    return World(
        campus,
        point,
        section,
        drop,
        host,
        member,
        ApiClient().login(host),
        ApiClient().login(member),
        fake,
    )


@pytest.fixture
def marshal_api(world: World) -> ApiClient:
    user = make_user(world.section, "Marshal Person")
    Role.objects.create(user=user, role=RoleName.MARSHAL)
    return ApiClient().login(user)
