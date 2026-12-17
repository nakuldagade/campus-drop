import { isApiError } from "@/lib/api";
import type { ScenesPaymentOut } from "@/lib/api";

export const EVENT_SLUG = "trinity-2027";
export const MAX_GUESTS = 10;
export const PREORDER_CAP_PAISE = 100_000;
export const MIN_PAYMENT_POLL_MS = 5_000;
export const RECONCILE_POLL_MS = 10_000;
export const UNKNOWN_BOOKING_COPY = "Check your bookings in the Swiggy app before trying again.";

export const BOOKING_STATUS: Record<string, string> = {
  draft: "Not sent",
  placing: "Booking...",
  pending_payment: "Awaiting payment",
  confirmed: "Confirmed",
  failed: "Failed",
  cancelled: "Cancelled",
  refund_initiated: "Refund started",
  unknown: "Not confirmed yet",
};

const COPY: Record<string, string> = {
  "swiggy-not-connected": "Connect Swiggy in Profile to see what is around campus.",
  "swiggy-reauth-required": "Your Swiggy connection expired. Connect it again in Profile.",
  "registration-closed": "Pass registration is not open right now.",
  "passes-exhausted": "All passes are taken.",
  "profile-incomplete": "Add your name and section in Profile, then register.",
  "vendor-closed": "That vendor or item is no longer available. Refresh and choose again.",
  "slot-full": "That slot is full. Pick another pickup slot.",
  "slot-closed": "Pre-orders for that slot have closed. Pick another.",
  "preorder-limit": "You already have the most active pre-orders allowed (3).",
  "preorder-not-active": "That pre-order can no longer be cancelled.",
  "cart-cap-exceeded": "Pre-orders are limited to ₹1,000.",
  "confirmation-invalid": "This review expired. Close it and review again.",
  "price-changed": "The price changed. Close this and review again.",
  "dineout-slot-unavailable": "That table or deal is no longer offered. Pick another.",
  "dineout-paid-deal-unsupported": "Paid deals can be booked in the Swiggy app.",
  "scenes-checkout-unavailable": "Not bookable here.",
  "already-booked": "You already have this booking. Check My bookings.",
  "booking-in-progress": `A booking is already in progress. ${UNKNOWN_BOOKING_COPY}`,
  forbidden: "You don't have the role for this.",
};

export function festErrorCopy(e: unknown): string | undefined {
  return isApiError(e) ? COPY[e.slug] : undefined;
}

/** Only ever as fast as the server says, and never under 5 s. */
export function scenesPollInterval(payment: ScenesPaymentOut | null | undefined): number | false {
  if (!payment || payment.next_poll_after_ms === null) return false;
  return Math.max(MIN_PAYMENT_POLL_MS, payment.next_poll_after_ms);
}

/** YYYY-MM-DD in IST, `plusDays` from now. */
export function istDate(plusDays = 0, now = Date.now()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(
    new Date(now + plusDays * 86_400_000),
  );
}
