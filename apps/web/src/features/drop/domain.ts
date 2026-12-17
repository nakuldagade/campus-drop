import type { CapState, PaymentOut, PaymentUiState, RoomStatus, TrackOut } from "@/lib/api";

/** Our product rule, not a Swiggy limit (docs/swiggy-dependencies.md). Display only. */
export const CART_CAP_PAISE = 100_000;
/** Basis points: warn at >= 80 %, block above 100 %. */
export const WARN_BP = 8_000;
export const BLOCK_BP = 10_000;

export function capStateFromRatio(ratioBp: number): CapState {
  if (ratioBp > BLOCK_BP) return "blocked";
  if (ratioBp >= WARN_BP) return "warn";
  return "ok";
}

/* ---- polling policies (ADR 0014, 0016, live finding on tracking) ---- */
export const ROOM_POLL_MS = 2_500;
export const PAYMENT_MIN_POLL_MS = 5_000;
export const TRACK_MIN_POLL_MS = 10_000;
export const ORDER_CHECKING_POLL_MS = 10_000;

/** Room state stops polling once the order screens take over (ADR 0014). */
const ROOM_POLL_STOPS = new Set<RoomStatus>([
  "PENDING_PAYMENT",
  "PLACED",
  "TRACKING",
  "AT_POINT",
  "HANDED_OVER",
  "CANCELLED",
]);
export function roomPollInterval(status: RoomStatus | undefined): number | false {
  return status && ROOM_POLL_STOPS.has(status) ? false : ROOM_POLL_MS;
}

/** The server decides; we never go below 5 s. `null` from the server means stop. */
export function paymentPollInterval(payment: PaymentOut | undefined): number | false {
  if (!payment || payment.next_poll_after_ms === null) return false;
  return Math.max(PAYMENT_MIN_POLL_MS, payment.next_poll_after_ms);
}

const TRACK_STOPS = new Set<RoomStatus>(["AT_POINT", "HANDED_OVER", "CANCELLED", "FAILED"]);
export function trackPollInterval(track: TrackOut | undefined): number | false {
  if (!track) return TRACK_MIN_POLL_MS;
  if (TRACK_STOPS.has(track.room_status)) return false;
  return Math.max(TRACK_MIN_POLL_MS, track.next_poll_after_ms);
}

/* ---- status groups ---- */
export const EDITABLE: RoomStatus[] = ["DRAFT"];
export const HOST_CHECKOUT: RoomStatus[] = [
  "LOCKED",
  "SYNCED",
  "AWAITING_CONFIRM",
  "CART_CHANGED",
  "FAILED",
];
export const PLACED_OR_LATER: RoomStatus[] = ["PLACED", "TRACKING", "AT_POINT", "HANDED_OVER"];
export const SYNC_ALLOWED: RoomStatus[] = [
  "LOCKED",
  "SYNCED",
  "AWAITING_CONFIRM",
  "CART_CHANGED",
  "FAILED",
];

export const STATUS_LABEL: Record<RoomStatus, string> = {
  DRAFT: "Open",
  LOCKED: "Locked",
  SYNCED: "Cart synced",
  AWAITING_CONFIRM: "Awaiting confirmation",
  PLACING: "Checking with Swiggy",
  PENDING_PAYMENT: "Waiting for payment",
  PLACED: "Placed",
  TRACKING: "On the way",
  AT_POINT: "At the pickup point",
  HANDED_OVER: "Handed over",
  CART_CHANGED: "Cart changed",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

/** Room-level copy shown on the order screen for every status. */
export const ORDER_STATUS_COPY: Record<RoomStatus, { title: string; body: string }> = {
  DRAFT: { title: "Room is open", body: "This room has no order yet." },
  LOCKED: { title: "Room locked", body: "The host is preparing the cart." },
  SYNCED: { title: "Cart synced", body: "The host is reviewing the order." },
  AWAITING_CONFIRM: { title: "Waiting for the host", body: "The host is confirming the order." },
  PLACING: {
    title: "We're checking your order with Swiggy",
    body: "Don't place it again. This page updates by itself.",
  },
  PENDING_PAYMENT: {
    title: "Waiting for payment",
    body: "This order is not placed until Swiggy confirms the payment.",
  },
  PLACED: { title: "Order placed with Swiggy", body: "Your pickup code is below." },
  TRACKING: { title: "On the way", body: "Swiggy is delivering to the pickup point." },
  AT_POINT: { title: "At the pickup point", body: "Show your code to the marshal." },
  HANDED_OVER: { title: "Handed over", body: "Enjoy your meal." },
  CART_CHANGED: {
    title: "The cart changed",
    body: "Nothing was ordered. The host needs to sync and review again.",
  },
  FAILED: {
    title: "The order did not go through",
    body: "Nothing was ordered, or we could not confirm it. Check the Swiggy app before trying again.",
  },
  CANCELLED: {
    title: "Order cancelled",
    body: "If you paid, Swiggy will refund you. To cancel after placing, use the Swiggy app.",
  },
};

/** ADR 0016 copy, used when the server message is missing. */
export const PAYMENT_COPY: Record<PaymentUiState, string> = {
  pending: "Waiting for your UPI payment.",
  paid: "Payment received. Order placed.",
  failed: "Payment failed. No order was placed. You can try again.",
  refund_initiated: "Payment refunded by Swiggy. No order was placed.",
  cancelled: "Order cancelled. If you paid, Swiggy will refund you.",
  cart_changed: "Your cart changed before payment. Review and place again.",
  unresolved: "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice.",
};

export const NOT_PLACED_NOTE = "This order is not placed until Swiggy confirms the payment.";

/** Only http(s) links from the server are rendered as anchors. */
export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null;
  } catch {
    return null;
  }
}

export function safeUpiLink(url: string | null | undefined): string | null {
  return url && url.startsWith("upi://pay?") ? url : null;
}

/** "mm:ss" for a non-negative number of seconds, or "h:mm:ss" past an hour. */
export function formatCountdown(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(sec).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Fresh key for each opened ConfirmSheet (ADR 0012). */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}
