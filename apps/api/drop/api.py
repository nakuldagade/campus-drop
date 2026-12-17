"""M1 drop routers: discovery, rooms, orders, marshal. Handlers stay thin; logic is in services.

Contract: docs/api-contract-m1.md.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from asgiref.sync import sync_to_async
from django.http import HttpRequest, HttpResponse
from ninja import Header, Router, Schema, Status
from ninja.params.functions import Query

from core.auth import SessionAuth
from core.models import User
from core.ratelimit import enforce
from core.schemas import ProblemOut
from core.services import idempotency
from drop import schemas as s
from drop.errors import PreconditionRequired, VersionConflict
from drop.services import (
    confirmation_food,
    discovery,
    marshal,
    orders,
    payment,
    placement,
    rooms,
    sync,
    tracking,
    views,
)

router = Router(tags=["drop"], auth=SessionAuth())

SWIGGY_ERRORS = (502, 503, 504)
RoomCode = str
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def _errors(*codes: int) -> dict[int, type[ProblemOut]]:
    return dict.fromkeys((401, 429, *codes), ProblemOut)


def _user(request: HttpRequest) -> User:
    return cast("User", request.auth)  # type: ignore[attr-defined]


async def _fresh_user(request: HttpRequest) -> User:
    """The caller with section and campus loaded (services read them synchronously)."""
    return await User.objects.select_related("section__campus").aget(pk=_user(request).pk)


async def _idempotent[T: Schema](  # noqa: PLR0917
    user: User,
    key: str | None,
    path: str,
    body: Any,
    model: type[T],
    work: Callable[[], Awaitable[tuple[int, dict[str, Any]]]],
    *,
    required: bool,
) -> Status[T]:
    """Run `work` once per Idempotency-Key: a completed key replays its stored response."""
    if not key:
        if required:
            raise PreconditionRequired("Send an Idempotency-Key header.")
        status, data = await work()
        return Status(status, model.model_validate(data))
    outcome = await sync_to_async(idempotency.begin)(user, key, "POST", path, body)
    if outcome.replay:
        return Status(cast("int", outcome.status), model.model_validate(outcome.body))
    try:
        status, data = await work()
        result = model.model_validate(data)
    except BaseException:
        await sync_to_async(idempotency.abandon)(outcome.record)
        raise
    await sync_to_async(idempotency.complete)(
        outcome.record, status, result.model_dump(mode="json")
    )
    return Status(status, result)


# ------------------------------------------------------------------------------ discovery
@router.get(
    "/swiggy/addresses",
    response={200: s.AddressesOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="The caller's saved Swiggy addresses (empty when none are saved)",
    operation_id="swiggy_addresses",
)
async def swiggy_addresses(request: HttpRequest, page: int = Query(1, ge=1)) -> Any:
    await enforce(request, "swiggy-addresses", "20/m", per="user")
    return await discovery.addresses(_user(request), page)


@router.get(
    "/restaurants",
    response={200: s.RestaurantsOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Search OPEN restaurants within the campus radius",
    operation_id="restaurants_search",
)
async def restaurants_search(
    request: HttpRequest,
    q: str = Query(..., min_length=1, max_length=64),
    address_id: str = Query(..., pattern=s.ID_PATTERN),
    offset: int = Query(0, ge=0, le=10000),
) -> Any:
    await enforce(request, "restaurants", "30/m", per="user")
    return await discovery.restaurants(_user(request), q, address_id, offset)


@router.get(
    "/restaurants/{restaurant_id}/menu",
    response={200: s.MenuOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="One page of a restaurant menu",
    operation_id="restaurant_menu",
)
async def restaurant_menu(
    request: HttpRequest,
    restaurant_id: str,
    address_id: str = Query(..., pattern=s.ID_PATTERN),
    page: int = Query(1, ge=1),
) -> Any:
    await enforce(request, "restaurant-menu", "60/m", per="user")
    return await discovery.menu(_user(request), restaurant_id, address_id, page)


@router.get(
    "/menu/search",
    response={200: s.MenuSearchOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Search menu items",
    operation_id="menu_search",
)
async def menu_search(  # noqa: PLR0917
    request: HttpRequest,
    q: str = Query(..., min_length=1, max_length=64),
    address_id: str = Query(..., pattern=s.ID_PATTERN),
    restaurant_id: str | None = Query(None, pattern=s.ID_PATTERN),
    veg_only: bool = False,
    offset: int = Query(0, ge=0, le=10000),
) -> Any:
    await enforce(request, "menu-search", "30/m", per="user")
    return await discovery.menu_search(
        _user(request),
        q=q,
        address_id=address_id,
        restaurant_id=restaurant_id,
        veg_only=veg_only,
        offset=offset,
    )


# ------------------------------------------------------------------------------ rooms
@router.post(
    "/rooms",
    response={201: s.RoomState, **_errors(403, 404, 409, 422, 428, *SWIGGY_ERRORS)},
    summary="Create a group room (optionally splitting from a full one)",
    operation_id="room_create",
)
async def room_create(
    request: HttpRequest, payload: s.RoomCreateIn, idempotency_key: IdempotencyKey = None
) -> Any:
    await enforce(request, "room-create", "10/h", per="user")
    user = await _fresh_user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        state = await rooms.create_room(
            user,
            drop_id=payload.drop_id,
            restaurant_id=payload.restaurant_id,
            address_id=payload.address_id,
            ack=payload.replace_swiggy_cart_ack,
            split_from_code=payload.split_from_code,
            move_my_lines=payload.move_my_lines,
        )
        return 201, state

    return await _idempotent(
        user,
        idempotency_key,
        "/rooms",
        payload.model_dump(mode="json"),
        s.RoomState,
        work,
        required=True,
    )


@router.get(
    "/rooms/mine",
    response={200: s.MineOut, **_errors()},
    summary="Rooms I am a member of",
    operation_id="rooms_mine",
)
async def rooms_mine(request: HttpRequest) -> Any:
    await enforce(request, "rooms-mine", "60/m", per="user")
    return {"rooms": await sync_to_async(views.rooms_mine)(_user(request))}


@router.get(
    "/rooms/{code}",
    response={200: s.RoomGetOut, **_errors(404)},
    summary="Share-link preview, plus the state for members",
    operation_id="room_get",
)
async def room_get(request: HttpRequest, code: str) -> Any:
    await enforce(request, "room-get", "60/m", per="user")
    user = await _fresh_user(request)
    return await sync_to_async(rooms.room_get)(user, code)


@router.post(
    "/rooms/{code}/join",
    response={200: s.RoomState, **_errors(404, 409, 422)},
    summary="Join a room",
    operation_id="room_join",
)
async def room_join(request: HttpRequest, code: str, idempotency_key: IdempotencyKey = None) -> Any:
    await enforce(request, "room-join", "30/h", per="user")
    user = await _fresh_user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        return 200, await sync_to_async(rooms.join_room)(user, code)

    return await _idempotent(
        user,
        idempotency_key,
        f"/rooms/{views.normalise_code(code)}/join",
        {},
        s.RoomState,
        work,
        required=False,
    )


@router.get(
    "/rooms/{code}/menu",
    response={200: s.MenuOut, **_errors(403, 404, 409, 422, *SWIGGY_ERRORS)},
    summary="The room's menu through the host's connection",
    operation_id="room_menu",
)
async def room_menu(
    request: HttpRequest,
    code: str,
    page: int = Query(1, ge=1),
    q: str | None = Query(None, min_length=1, max_length=64),
) -> Any:
    await enforce(request, "room-menu", "60/m", per="user")
    return await discovery.room_menu(await _fresh_user(request), code, page, q)


def _if_match(value: str | None) -> int:
    if value is None:
        raise PreconditionRequired("Send an If-Match header with the room version.")
    try:
        return int(value.strip().removeprefix("W/").strip('"'))
    except ValueError:
        raise VersionConflict() from None


@router.put(
    "/rooms/{code}/lines",
    response={200: s.RoomState, **_errors(403, 404, 409, 412, 422, 428, *SWIGGY_ERRORS)},
    summary="Replace one member's lines",
    operation_id="room_lines_put",
)
async def room_lines_put(
    request: HttpRequest,
    code: str,
    payload: s.LinesPutIn,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> Any:
    await enforce(request, "room-lines", "60/m", per="user")
    return await rooms.put_lines(
        await _fresh_user(request),
        code,
        if_match=_if_match(if_match),
        member_id=payload.member_id,
        lines=payload.lines,
    )


@router.get(
    "/rooms/{code}/state",
    response={200: s.RoomState, 204: None, **_errors(403, 404)},
    summary="Poll the room (204 when unchanged). Never calls Swiggy",
    operation_id="room_state",
)
async def room_state(
    request: HttpRequest, response: HttpResponse, code: str, since: int | None = None
) -> Any:
    await enforce(request, "room-state", "90/m", per="user")
    user = await _fresh_user(request)
    version, state = await sync_to_async(rooms.state_since)(user, code, since)
    response["X-Room-Version"] = str(version)
    if state is None:
        return Status(204, None)
    return Status(200, state)


@router.post(
    "/rooms/{code}/lock",
    response={200: s.RoomState, **_errors(403, 404, 409)},
    summary="Lock the room early (host)",
    operation_id="room_lock",
)
async def room_lock(request: HttpRequest, code: str) -> Any:
    await enforce(request, "room-lock", "10/m", per="user")
    user = await _fresh_user(request)
    return await sync_to_async(rooms.lock_room)(user, code)


@router.post(
    "/rooms/{code}/sync",
    response={200: s.RoomState, **_errors(403, 404, 409, 422, *SWIGGY_ERRORS)},
    summary="Replace the host's Swiggy cart with the room's items",
    operation_id="room_sync",
)
async def room_sync(request: HttpRequest, code: str, payload: s.SyncIn) -> Any:
    await enforce(request, "room-sync", "6/m", per="user")
    return await sync.sync_room(
        await _fresh_user(request), code, ack=payload.replace_swiggy_cart_ack
    )


@router.get(
    "/rooms/{code}/coupons",
    response={200: s.CouponsOut, **_errors(403, 404, 409, 422, *SWIGGY_ERRORS)},
    summary="Coupons for the synced cart",
    operation_id="room_coupons",
)
async def room_coupons(
    request: HttpRequest,
    code: str,
    payment_method: s.PaymentMethodLit = Query(...),  # noqa: B008
) -> Any:
    await enforce(request, "room-coupons", "10/m", per="user")
    return await sync.list_coupons(await _fresh_user(request), code, payment_method)


@router.post(
    "/rooms/{code}/coupon",
    response={200: s.RoomState, **_errors(403, 404, 409, 422, *SWIGGY_ERRORS)},
    summary="Apply or remove a coupon",
    operation_id="room_coupon_apply",
)
async def room_coupon_apply(request: HttpRequest, code: str, payload: s.CouponIn) -> Any:
    await enforce(request, "room-coupon", "10/m", per="user")
    return await sync.set_coupon(
        await _fresh_user(request), code, payload.code, payload.payment_method
    )


@router.get(
    "/rooms/{code}/payment-options",
    response={200: s.PaymentOptionsOut, **_errors(403, 404, 409, *SWIGGY_ERRORS)},
    summary="COD and UPI availability from Swiggy",
    operation_id="room_payment_options",
)
async def room_payment_options(request: HttpRequest, code: str) -> Any:
    await enforce(request, "room-payment-options", "10/m", per="user")
    return await sync.payment_options(await _fresh_user(request), code)


@router.post(
    "/rooms/{code}/confirmation",
    response={201: s.ConfirmationOut, **_errors(403, 404, 409, 412, 422, *SWIGGY_ERRORS)},
    summary="Issue a single-use confirmation token for what the host saw",
    operation_id="room_confirmation",
)
async def room_confirmation(request: HttpRequest, code: str, payload: s.ConfirmationIn) -> Any:
    await enforce(request, "room-confirmation", "5/m", per="user")
    # No stored replay: the token string must never be written to the database (ADR 0011).
    result = await confirmation_food.request_confirmation(
        await _fresh_user(request),
        code,
        method=payload.payment_method,
        expected_to_pay=payload.expected_to_pay_paise,
        expected_version=payload.expected_version,
    )
    return Status(201, result)


@router.post(
    "/rooms/{code}/place",
    response={
        201: s.PlaceOut,
        202: s.PlaceOut,
        **_errors(403, 404, 409, 422, 428, *SWIGGY_ERRORS),
    },
    summary="Place the confirmed order once",
    operation_id="room_place",
)
async def room_place(
    request: HttpRequest, code: str, payload: s.PlaceIn, idempotency_key: IdempotencyKey = None
) -> Any:
    await enforce(request, "room-place", "5/m", per="user")
    user = await _fresh_user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        return await placement.place(user, code, payload.confirmation_token)

    return await _idempotent(
        user,
        idempotency_key,
        f"/rooms/{views.normalise_code(code)}/place",
        payload.model_dump(mode="json"),
        s.PlaceOut,
        work,
        required=True,
    )


@router.post(
    "/rooms/{code}/cancel",
    response={200: s.RoomState, **_errors(403, 404, 409)},
    summary="Cancel the room before placing (host)",
    operation_id="room_cancel",
)
async def room_cancel(request: HttpRequest, code: str) -> Any:
    await enforce(request, "room-cancel", "10/m", per="user")
    return await rooms.cancel_room(await _fresh_user(request), code)


# ------------------------------------------------------------------------------ orders
@router.get(
    "/orders/{order_id}",
    response={200: s.OrderOut, **_errors(403, 404)},
    summary="One placement, with pickup code for members",
    operation_id="order_get",
)
async def order_get(request: HttpRequest, order_id: UUID) -> Any:
    await enforce(request, "order-get", "60/m", per="user")
    return await orders.order_get(_user(request), order_id)


@router.get(
    "/orders/{order_id}/payment-status",
    response={200: s.PaymentStatusOut, **_errors(403, 404, 409, *SWIGGY_ERRORS)},
    summary="Poll the UPI payment (at most one upstream check per 5 s)",
    operation_id="order_payment_status",
)
async def order_payment_status(request: HttpRequest, order_id: UUID) -> Any:
    await enforce(request, "order-payment", "30/m", per="user")
    return await payment.payment_status(_user(request), order_id)


@router.get(
    "/orders/{order_id}/track",
    response={200: s.TrackOut, **_errors(403, 404, 409, *SWIGGY_ERRORS)},
    summary="Track the order (upstream at most once per 10 s per order)",
    operation_id="order_track",
)
async def order_track(request: HttpRequest, order_id: UUID) -> Any:
    await enforce(request, "order-track", "12/m", per="user")
    return await tracking.track(_user(request), order_id)


@router.get(
    "/orders/{order_id}/split",
    response={200: s.SplitOut, **_errors(403, 404, 409)},
    summary="The split ledger",
    operation_id="order_split",
)
async def order_split(request: HttpRequest, order_id: UUID) -> Any:
    await enforce(request, "order-split", "60/m", per="user")
    return await sync_to_async(orders.get_split)(_user(request), order_id)


@router.post(
    "/orders/{order_id}/split/{member_id}/mark-paid",
    response={200: s.SplitOut, **_errors(403, 404, 409)},
    summary="Member marks paid; host confirms",
    operation_id="order_split_mark_paid",
)
async def order_split_mark_paid(request: HttpRequest, order_id: UUID, member_id: UUID) -> Any:
    await enforce(request, "order-split-mark", "30/m", per="user")
    return await sync_to_async(orders.mark_paid)(_user(request), order_id, member_id)


@router.put(
    "/orders/{order_id}/split/host-vpa",
    response={204: None, **_errors(403, 404, 422)},
    summary="Set or clear the host's optional UPI ID for pay-back links",
    operation_id="order_split_host_vpa",
)
async def order_split_host_vpa(
    request: HttpRequest, order_id: UUID, payload: s.HostVpaIn
) -> Status[None]:
    await enforce(request, "order-split-vpa", "10/m", per="user")
    await sync_to_async(orders.set_host_vpa)(_user(request), order_id, payload.vpa)
    return Status(204, None)


# ------------------------------------------------------------------------------ marshal
@router.get(
    "/marshal/queue",
    response={200: s.MarshalQueueOut, **_errors(403, 404, 422)},
    summary="Placed orders for a drop (marshal)",
    operation_id="marshal_queue",
)
async def marshal_queue(
    request: HttpRequest, drop_id: UUID | None = None, kind: Literal["drop_order"] = "drop_order"
) -> Any:
    await enforce(request, "marshal-queue", "60/m", per="user")
    return await sync_to_async(marshal.queue)(await _fresh_user(request), drop_id)


@router.post(
    "/marshal/handover",
    response={200: s.HandoverOut, **_errors(400, 403, 404, 409, 422)},
    summary="Hand over by pickup code (marshal)",
    operation_id="marshal_handover",
)
async def marshal_handover(request: HttpRequest, payload: s.HandoverIn) -> Any:
    await enforce(request, "marshal-handover", "30/m", per="user")
    return await sync_to_async(marshal.handover)(
        await _fresh_user(request), payload.drop_id, payload.code
    )
