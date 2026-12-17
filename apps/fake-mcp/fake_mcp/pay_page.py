"""The fake UPI bridge page (the `bridgeUrl` target in fake mode).

GET  /_fake/pay/{paasId}  a plain page with "Simulate paid" and "Simulate failed" buttons
POST /_fake/pay/{paasId}  form field outcome=paid|failed; the next check_payment_status settles
GET  /_fake/track/{orderId}  a placeholder for the fake `trackUrl`
Nothing here looks like Swiggy: no logos, fonts or brand colours.
"""

from __future__ import annotations

import html

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

from fake_mcp.state import FakeState

_OUTCOMES = {"paid": "SUCCESS", "failed": "FAILED"}


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title></head>"
        "<body style='font-family:system-ui;max-width:28rem;margin:2rem auto'>"
        f"{body}</body></html>",
        status_code=status,
    )


async def pay(request: Request) -> Response:
    state: FakeState = request.app.state.fake
    paas_id = request.path_params["paas_id"]
    payment = state.find_payment(paas_id)
    if payment is None:
        return _page("Unknown payment", "<h1>Unknown payment</h1>", 404)
    safe = html.escape(paas_id)
    if request.method == "POST":
        form = await request.form()
        outcome = _OUTCOMES.get(str(form.get("outcome", "")))
        if outcome is None:
            return _page("Bad request", "<h1>Choose paid or failed</h1>", 400)
        with state.lock:
            payment.forced = outcome
        return _page("Done", f"<h1>Simulated {html.escape(outcome)}</h1><p>{safe}</p>")
    return _page(
        "Fake UPI payment",
        "<h1>Fake UPI payment</h1><p>Test page of the fake MCP server. No money moves.</p>"
        f"<p>Payment {safe}: {html.escape(payment.status)}</p>"
        "<form method='post'><button name='outcome' value='paid'>Simulate paid</button> "
        "<button name='outcome' value='failed'>Simulate failed</button></form>",
    )


async def track(request: Request) -> Response:
    order_id = html.escape(request.path_params["order_id"])
    return _page("Fake tracking", f"<h1>Fake tracking</h1><p>Order {order_id}</p>")


routes = [
    Route("/_fake/pay/{paas_id}", pay, methods=["GET", "POST"]),
    Route("/_fake/track/{order_id}", track, methods=["GET"]),
]
