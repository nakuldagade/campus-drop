"""M3 problem types (contract section 2). All map through core.errors' single handler."""

from __future__ import annotations

from core.errors import DomainError


def _problem(slug: str, status: int, title: str, detail: str) -> type[DomainError]:
    name = "".join(p.capitalize() for p in slug.split("-"))
    return type(
        name,
        (DomainError,),
        {"slug": slug, "status": status, "title": title, "default_detail": detail},
    )


EventNotFound = _problem("event-not-found", 404, "Event not found", "That event is not available.")
RegistrationClosed = _problem(
    "registration-closed", 409, "Registration closed", "Pass registration is not open right now."
)
PassesExhausted = _problem("passes-exhausted", 409, "No passes left", "All passes are taken.")
VendorClosed = _problem(
    "vendor-closed", 409, "Vendor unavailable", "That vendor or item is not available."
)
SlotFull = _problem("slot-full", 409, "Slot full", "Pick another pickup slot.")
SlotClosed = _problem("slot-closed", 409, "Slot closed", "Pre-orders for that slot have closed.")
PreorderLimit = _problem(
    "preorder-limit", 409, "Too many pre-orders", "You already have the maximum active pre-orders."
)
PreorderNotActive = _problem(
    "preorder-not-active", 409, "Cannot cancel", "That pre-order can no longer be cancelled."
)
DineoutSlotUnavailable = _problem(
    "dineout-slot-unavailable", 409, "Slot unavailable", "That slot or deal is no longer offered."
)
DineoutPaidDealUnsupported = _problem(
    "dineout-paid-deal-unsupported",
    422,
    "Paid deals are not booked here",
    "Paid deals can be booked in the Swiggy app.",
)
ScenesCheckoutUnavailable = _problem(
    "scenes-checkout-unavailable", 409, "Not bookable here", "This ticket is not bookable here."
)
BookingInProgress = _problem(
    "booking-in-progress",
    409,
    "Booking in progress",
    "Check your bookings in the Swiggy app before trying again.",
)
AlreadyBooked = _problem(
    "already-booked",
    409,
    "Already booked",
    "This booking is already confirmed or awaiting payment.",
)
