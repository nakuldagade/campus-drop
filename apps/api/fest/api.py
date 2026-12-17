"""M3 Fest routers: event and passes, food court, Scenes, Dineout, bookings. Handlers stay thin.

Contract: docs/api-contract-m3.md.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast
from uuid import UUID

from asgiref.sync import sync_to_async
from django.http import HttpRequest
from ninja import Router, Status
from ninja.params.functions import Query

from core.auth import SessionAuth
from core.models import User
from core.ratelimit import enforce
from core.schemas import ProblemOut
from drop.api import IdempotencyKey, _idempotent
from fest import schemas as s
from fest.services import bookings, dineout, handover, passes, preorders, scenes

router = Router(tags=["fest"], auth=SessionAuth())

SWIGGY_ERRORS = (502, 503, 504)


def _errors(*codes: int) -> dict[int, type[ProblemOut]]:
    return dict.fromkeys((401, 429, *codes), ProblemOut)


async def _user(request: HttpRequest) -> User:
    """The caller with section and campus loaded (services read them synchronously)."""
    pk = cast("User", request.auth).pk  # type: ignore[attr-defined]
    return await User.objects.select_related("section__campus").aget(pk=pk)


# ------------------------------------------------------------------------------ event and passes
@router.get(
    "/fest/events/{slug}",
    response={200: s.EventOut, **_errors(404)},
    summary="Fest event page: schedule, registration, your pass and verify keys",
    operation_id="fest_event_get",
)
async def fest_event_get(request: HttpRequest, slug: str) -> Any:
    await enforce(request, "fest-event", "60/m", per="user")
    return await sync_to_async(passes.event_page)(await _user(request), slug)


@router.post(
    "/fest/events/{slug}/pass",
    response={200: s.PassOut, 201: s.PassOut, **_errors(403, 404, 409, 422)},
    summary="Register for a pass (idempotent per user)",
    operation_id="fest_pass_register",
)
async def fest_pass_register(request: HttpRequest, slug: str) -> Any:
    await enforce(request, "fest-register", "10/h", per="user")
    status, body = await sync_to_async(passes.register)(await _user(request), slug)
    return Status(status, body)


@router.get(
    "/fest/passes/me",
    response={200: s.PassesOut, **_errors()},
    summary="Your passes",
    operation_id="fest_passes_me",
)
async def fest_passes_me(request: HttpRequest) -> Any:
    await enforce(request, "fest-passes", "60/m", per="user")
    return await sync_to_async(passes.my_passes)(await _user(request))


@router.post(
    "/fest/passes/verify",
    response={200: s.VerifyOut, **_errors(403, 422)},
    summary="Verify a pass at the gate and check in (volunteer)",
    operation_id="fest_pass_verify",
)
async def fest_pass_verify(request: HttpRequest, payload: s.VerifyIn) -> Any:
    await enforce(request, "fest-verify", "120/m", per="user")
    return await sync_to_async(passes.verify_pass)(
        await _user(request),
        token=payload.token,
        short_code=payload.short_code,
        check_in=payload.check_in,
        scanned_at=payload.scanned_at,
    )


# ------------------------------------------------------------------------------ food court
@router.get(
    "/fest/vendors",
    response={200: s.VendorsOut, **_errors(404)},
    summary="Food-court vendors and pickup slots (not Swiggy)",
    operation_id="fest_vendors",
)
async def fest_vendors(request: HttpRequest, event: str | None = None) -> Any:
    await enforce(request, "fest-vendors", "60/m", per="user")
    return await sync_to_async(preorders.vendors)(event)


@router.post(
    "/fest/preorders",
    response={201: s.PreorderOut, **_errors(404, 409, 422, 428)},
    summary="Pre-order from a food-court vendor (pay the vendor at pickup)",
    operation_id="fest_preorder_create",
)
async def fest_preorder_create(
    request: HttpRequest, payload: s.PreorderIn, key: IdempotencyKey = None
) -> Any:
    await enforce(request, "fest-preorder", "10/h", per="user")
    user = await _user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        lines = [(line.item_id, line.quantity) for line in payload.lines]
        body = await sync_to_async(preorders.create)(
            user, payload.vendor_id, payload.slot_id, lines
        )
        return 201, body

    return await _idempotent(
        user,
        key,
        "/fest/preorders",
        payload.model_dump(mode="json"),
        s.PreorderOut,
        work,
        required=True,
    )


@router.get(
    "/fest/preorders/me",
    response={200: s.PreordersOut, **_errors()},
    summary="Your pre-orders and pickup codes",
    operation_id="fest_preorders_me",
)
async def fest_preorders_me(request: HttpRequest) -> Any:
    await enforce(request, "fest-preorders", "60/m", per="user")
    return await sync_to_async(preorders.mine)(await _user(request))


@router.post(
    "/fest/preorders/{preorder_id}/cancel",
    response={200: s.PreorderOut, **_errors(404, 409)},
    summary="Cancel a pre-order before the slot cut-off",
    operation_id="fest_preorder_cancel",
)
async def fest_preorder_cancel(request: HttpRequest, preorder_id: UUID) -> Any:
    await enforce(request, "fest-preorder-cancel", "10/h", per="user")
    return await sync_to_async(preorders.cancel)(await _user(request), preorder_id)


@router.get(
    "/fest/marshal/queue",
    response={200: s.FestQueueOut, **_errors(403, 404, 422)},
    summary="Pre-orders for a pickup slot (marshal)",
    operation_id="fest_marshal_queue",
)
async def fest_marshal_queue(request: HttpRequest, slot_id: UUID) -> Any:
    await enforce(request, "marshal-queue", "60/m", per="user")
    return await sync_to_async(handover.queue)(await _user(request), slot_id)


@router.post(
    "/fest/marshal/handover",
    response={200: s.FestQueueRowOut, **_errors(400, 403, 404, 409, 422)},
    summary="Hand over a pre-order by pickup code (marshal)",
    operation_id="fest_marshal_handover",
)
async def fest_marshal_handover(request: HttpRequest, payload: s.FestHandoverIn) -> Any:
    await enforce(request, "marshal-handover", "30/m", per="user")
    return await sync_to_async(handover.handover)(
        await _user(request), payload.slot_id, payload.code
    )


# ------------------------------------------------------------------------------ scenes
@router.get(
    "/scenes/nearby",
    response={200: s.NearbyOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Events near campus",
    operation_id="scenes_nearby",
)
async def scenes_nearby(
    request: HttpRequest,
    query: str | None = Query(None, min_length=1, max_length=64),
    collection: str | None = Query(None, pattern=s.ID_PATTERN),
) -> Any:
    await enforce(request, "scenes-nearby", "30/m", per="user")
    return await scenes.nearby(await _user(request), query, collection)


@router.get(
    "/scenes/events/{event_id}",
    response={200: s.ScenesEventOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Event shows and tickets",
    operation_id="scenes_event_get",
)
async def scenes_event_get(request: HttpRequest, event_id: str) -> Any:
    await enforce(request, "scenes-event", "30/m", per="user")
    return await scenes.event(await _user(request), event_id)


@router.post(
    "/scenes/cart",
    response={201: s.CartOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Create an event cart",
    operation_id="scenes_cart_create",
)
async def scenes_cart_create(
    request: HttpRequest, payload: s.CartIn, key: IdempotencyKey = None
) -> Any:
    await enforce(request, "scenes-cart", "10/m", per="user")
    user = await _user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        return 201, await scenes.cart(user, **payload.model_dump())

    return await _idempotent(
        user,
        key,
        "/scenes/cart",
        payload.model_dump(mode="json"),
        s.CartOut,
        work,
        required=False,
    )


@router.post(
    "/scenes/confirmation",
    response={201: s.ScenesConfirmOut, **_errors(404, 409, 422)},
    summary="Confirmation token for an event booking",
    operation_id="scenes_confirmation",
)
async def scenes_confirmation(request: HttpRequest, payload: s.ScenesConfirmIn) -> Any:
    await enforce(request, "scenes-confirmation", "5/m", per="user")
    body = await sync_to_async(scenes.confirm)(
        await _user(request), payload.order_ref, payload.expected_amount_paise
    )
    return Status(201, body)


@router.post(
    "/scenes/order",
    response={
        201: s.ScenesPlaceOut,
        202: s.ScenesPlaceOut,
        **_errors(404, 409, 422, 428, *SWIGGY_ERRORS),
    },
    summary="Book the event (sent to Swiggy once)",
    operation_id="scenes_order_place",
)
async def scenes_order_place(
    request: HttpRequest, payload: s.ScenesOrderIn, key: IdempotencyKey = None
) -> Any:
    await enforce(request, "scenes-order", "5/m", per="user")
    user = await _user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        return await scenes.place(user, payload.order_ref, payload.confirmation_token)

    return await _idempotent(
        user,
        key,
        "/scenes/order",
        payload.model_dump(mode="json"),
        s.ScenesPlaceOut,
        work,
        required=True,
    )


@router.get(
    "/scenes/orders/{order_ref}",
    response={200: s.ScenesOrderOut, **_errors(404)},
    summary="Event booking status",
    operation_id="scenes_order_get",
)
async def scenes_order_get(request: HttpRequest, order_ref: UUID) -> Any:
    await enforce(request, "scenes-order-get", "60/m", per="user")
    return await scenes.order_get(await _user(request), order_ref)


@router.get(
    "/scenes/orders/{order_ref}/payment-status",
    response={200: s.ScenesPaymentStatusOut, **_errors(404, 409, *SWIGGY_ERRORS)},
    summary="UPI payment status (poll no faster than every 5 s)",
    operation_id="scenes_order_payment_status",
)
async def scenes_order_payment_status(request: HttpRequest, order_ref: UUID) -> Any:
    await enforce(request, "scenes-payment", "30/m", per="user")
    return await scenes.payment_status(await _user(request), order_ref)


# ------------------------------------------------------------------------------ dineout
@router.get(
    "/dineout/search",
    response={200: s.DineoutSearchOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Restaurants near campus with table booking",
    operation_id="dineout_search",
)
async def dineout_search(
    request: HttpRequest,
    q: str = Query(..., min_length=1, max_length=40),
    offset: int = Query(0, ge=0, le=10000),
) -> Any:
    await enforce(request, "dineout-search", "30/m", per="user")
    return await dineout.search(await _user(request), q, offset)


@router.get(
    "/dineout/{restaurant_id}/slots",
    response={200: s.DineoutSlotsOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Table slots and deals",
    operation_id="dineout_slots",
)
async def dineout_slots(request: HttpRequest, restaurant_id: str, date: date) -> Any:
    await enforce(request, "dineout-slots", "30/m", per="user")
    return await dineout.slots(await _user(request), restaurant_id, date)


@router.post(
    "/dineout/confirmation",
    response={201: s.DineoutConfirmOut, **_errors(409, 422, *SWIGGY_ERRORS)},
    summary="Confirmation token for a free table booking",
    operation_id="dineout_confirmation",
)
async def dineout_confirmation(request: HttpRequest, payload: s.DineoutConfirmIn) -> Any:
    await enforce(request, "dineout-confirmation", "5/m", per="user")
    return Status(201, await dineout.confirm(await _user(request), **payload.model_dump()))


@router.post(
    "/dineout/book",
    response={
        201: s.DineoutBookOut,
        202: s.DineoutBookOut,
        **_errors(404, 409, 422, 428, *SWIGGY_ERRORS),
    },
    summary="Book the table (sent to Swiggy once)",
    operation_id="dineout_book",
)
async def dineout_book(
    request: HttpRequest, payload: s.DineoutBookIn, key: IdempotencyKey = None
) -> Any:
    await enforce(request, "dineout-book", "5/m", per="user")
    user = await _user(request)

    async def work() -> tuple[int, dict[str, Any]]:
        return await dineout.book(user, payload.booking_ref, payload.confirmation_token)

    return await _idempotent(
        user,
        key,
        "/dineout/book",
        payload.model_dump(mode="json"),
        s.DineoutBookOut,
        work,
        required=True,
    )


# ------------------------------------------------------------------------------ bookings
@router.get(
    "/bookings/me",
    response={200: s.BookingsOut, **_errors()},
    summary="Your table and event bookings",
    operation_id="bookings_me",
)
async def bookings_me(request: HttpRequest) -> Any:
    await enforce(request, "bookings", "60/m", per="user")
    return await bookings.mine(await _user(request))
