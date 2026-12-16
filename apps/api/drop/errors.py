"""M1 problem types (contract section 2). All map through core.errors' single handler."""

from __future__ import annotations

from core.errors import DomainError


def _problem(slug: str, status: int, title: str, detail: str) -> type[DomainError]:
    name = "".join(p.capitalize() for p in slug.split("-"))
    return type(
        name,
        (DomainError,),
        {"slug": slug, "status": status, "title": title, "default_detail": detail},
    )


NotRoomMember = _problem("not-room-member", 403, "Not in this room", "Join the room to do that.")
HostOnly = _problem("host-only", 403, "Host only", "Only the room's host can do that.")
ProfileIncomplete = _problem(
    "profile-incomplete",
    422,
    "Finish your profile",
    "Add your name and section in your profile first.",
)
PreconditionRequired = _problem(
    "precondition-required", 428, "Precondition required", "A required header is missing."
)
VersionConflict = _problem(
    "version-conflict",
    412,
    "Room changed",
    "Someone just changed the room. Please check your items.",
)
DropNotOpen = _problem("drop-not-open", 409, "Drop closed", "This drop is no longer taking orders.")
AlreadyHostingInDrop = _problem(
    "already-hosting-in-drop", 409, "Already hosting", "You already host a room in this drop."
)
HostCartBusy = _problem(
    "host-cart-busy",
    409,
    "Swiggy cart in use",
    "Another room of yours is using your Swiggy cart. Finish or cancel it first.",
)
RestaurantNotOpen = _problem(
    "restaurant-not-open", 409, "Restaurant closed", "This restaurant is not open right now."
)
RestaurantOutOfRadius = _problem(
    "restaurant-out-of-radius",
    422,
    "Too far from campus",
    "This restaurant is too far from campus for a Drop.",
)
AddressNotFound = _problem(
    "address-not-found",
    422,
    "Address not found",
    "Pick one of your saved Swiggy addresses. Add it in the Swiggy app if it is missing.",
)
MenuItemUnavailable = _problem(
    "menu-item-unavailable",
    422,
    "Item unavailable",
    "That item is out of stock, needs customising, or is not on the menu.",
)
RoomStateConflict = _problem(
    "room-state-conflict", 409, "Not allowed now", "The room is not in a state that allows that."
)
RoomEmpty = _problem("room-empty", 409, "Room is empty", "Add at least one item first.")
CartCapExceeded = _problem(
    "cart-cap-exceeded",
    409,
    "Over the ₹1,000 cap",
    "Campus Drop orders are capped at ₹1,000. Remove items or split into a second room.",
)
CartReplaceAckRequired = _problem(
    "cart-replace-ack-required",
    422,
    "Acknowledge cart replacement",
    "Syncing replaces everything in your Swiggy cart. Please acknowledge that.",
)
SwiggyCartMismatch = _problem(
    "swiggy-cart-mismatch",
    409,
    "Swiggy cart differs",
    "Swiggy's cart does not match the room. Remove the affected items and sync again.",
)
PriceChanged = _problem(
    "price-changed", 409, "Price changed", "The cart changed since you looked. Review it again."
)
PaymentMethodUnavailable = _problem(
    "payment-method-unavailable",
    409,
    "Payment method unavailable",
    "Swiggy does not offer that payment method for this order.",
)
ConfirmationInvalid = _problem(
    "confirmation-invalid",
    409,
    "Confirmation invalid",
    "Please review and confirm your order again.",
)
CartChanged = _problem(
    "cart-changed",
    409,
    "Cart changed",
    "Your Swiggy cart changed before placing. Nothing was ordered. Sync and confirm again.",
)
PlacementInProgress = _problem(
    "placement-in-progress",
    409,
    "Already placing",
    "This order is being placed. Don't place it again.",
)
AlreadyPlaced = _problem("already-placed", 409, "Already placed", "This order was already placed.")
PaymentNotPending = _problem(
    "payment-not-pending", 409, "No payment pending", "There is no UPI payment to check."
)
SplitNotReady = _problem(
    "split-not-ready", 409, "Split not ready", "The split is available once the order is placed."
)
PickupCodeInvalid = _problem(
    "pickup-code-invalid", 400, "Code not recognised", "No active order matches that code."
)
PickupAttemptsExceeded = _problem(
    "pickup-attempts-exceeded",
    429,
    "Too many wrong codes",
    "Too many wrong codes. Try again in a few minutes.",
)
AlreadyHandedOver = _problem(
    "already-handed-over", 409, "Already handed over", "This order was already handed over."
)

CANCEL_AFTER_PLACING_COPY = "To cancel after placing, use the Swiggy app."
CHECKING_COPY = "We're checking your order with Swiggy. Don't place it again."
