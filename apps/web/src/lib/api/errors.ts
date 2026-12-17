import type { Problem, ProblemFieldError } from "./generated";

const PREFIX = "urn:campus-drop:problem:";

/** Slugs from the contract's problem catalogue, plus two client-side ones. */
export type ProblemSlug =
  | "validation-error"
  | "unauthenticated"
  | "csrf-failed"
  | "forbidden"
  | "account-disabled"
  | "not-found"
  | "rate-limited"
  | "email-domain-not-allowed"
  | "otp-invalid"
  | "otp-attempts-exceeded"
  | "otp-cooldown"
  | "email-unavailable"
  | "swiggy-not-connected"
  | "swiggy-reauth-required"
  | "swiggy-scope-insufficient"
  | "swiggy-rate-limited"
  | "swiggy-upstream-error"
  | "swiggy-timeout"
  | "swiggy-request-rejected"
  | "swiggy-tool-unavailable"
  | "swiggy-tool-error"
  | "not-room-member"
  | "host-only"
  | "profile-incomplete"
  | "precondition-required"
  | "version-conflict"
  | "drop-not-open"
  | "already-hosting-in-drop"
  | "host-cart-busy"
  | "restaurant-not-open"
  | "restaurant-out-of-radius"
  | "address-not-found"
  | "menu-item-unavailable"
  | "room-state-conflict"
  | "room-empty"
  | "cart-cap-exceeded"
  | "cart-replace-ack-required"
  | "swiggy-cart-mismatch"
  | "price-changed"
  | "payment-method-unavailable"
  | "confirmation-invalid"
  | "cart-changed"
  | "placement-in-progress"
  | "already-placed"
  | "payment-not-pending"
  | "split-not-ready"
  | "pickup-code-invalid"
  | "pickup-attempts-exceeded"
  | "already-handed-over"
  | "copilot-turn-limit"
  | "copilot-unavailable"
  | "budget-infeasible"
  | "no-candidates"
  | "plan-not-found"
  | "swap-no-alternative"
  | "schedule-not-allowed"
  | "event-not-found"
  | "registration-closed"
  | "passes-exhausted"
  | "vendor-closed"
  | "slot-full"
  | "slot-closed"
  | "preorder-limit"
  | "preorder-not-active"
  | "dineout-slot-unavailable"
  | "dineout-paid-deal-unsupported"
  | "scenes-checkout-unavailable"
  | "booking-in-progress"
  | "already-booked"
  | "internal-error"
  | "network" // client-side: request never reached the server
  | "unknown"; // client-side: non-problem+json failure

export class ApiError extends Error {
  readonly status: number;
  readonly slug: ProblemSlug;
  readonly title: string;
  readonly detail: string | undefined;
  readonly correlationId: string | undefined;
  readonly retryAfterSeconds: number | undefined;
  readonly fieldErrors: ProblemFieldError[];
  /** Problem members beyond the standard ones (order_id, cap_paise, attempts_remaining, ...). */
  readonly extras: Record<string, unknown>;

  constructor(init: {
    status: number;
    slug: ProblemSlug;
    title: string;
    detail?: string | undefined;
    correlationId?: string | undefined;
    retryAfterSeconds?: number | undefined;
    fieldErrors?: ProblemFieldError[] | undefined;
    extras?: Record<string, unknown> | undefined;
  }) {
    super(init.detail ?? init.title);
    this.name = "ApiError";
    this.status = init.status;
    this.slug = init.slug;
    this.title = init.title;
    this.detail = init.detail;
    this.correlationId = init.correlationId;
    this.retryAfterSeconds = init.retryAfterSeconds;
    this.fieldErrors = init.fieldErrors ?? [];
    this.extras = init.extras ?? {};
  }

  /** A string extra such as `order_id` or `room_code`, or undefined. */
  extraString(key: string): string | undefined {
    const v = this.extras[key];
    return typeof v === "string" ? v : undefined;
  }

  extraNumber(key: string): number | undefined {
    const v = this.extras[key];
    return typeof v === "number" ? v : undefined;
  }

  is(...slugs: ProblemSlug[]): boolean {
    return slugs.includes(this.slug);
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

const STANDARD = new Set([
  "type",
  "title",
  "status",
  "detail",
  "instance",
  "correlation_id",
  "retry_after_seconds",
  "errors",
  "report_id",
]);

function extrasOf(body: Partial<Problem> | null): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(body ?? {})) if (!STANDARD.has(k)) out[k] = v;
  return out;
}

export function fromProblem(
  body: Partial<Problem> | null,
  status: number,
  retryHeader?: string | null,
) {
  const slug = (
    body?.type?.startsWith(PREFIX) ? body.type.slice(PREFIX.length) : "unknown"
  ) as ProblemSlug;
  const headerSeconds = retryHeader ? Number.parseInt(retryHeader, 10) : NaN;
  return new ApiError({
    status,
    slug,
    title: body?.title ?? `Request failed (${status})`,
    detail: body?.detail,
    correlationId: body?.correlation_id,
    retryAfterSeconds:
      body?.retry_after_seconds ?? (Number.isFinite(headerSeconds) ? headerSeconds : undefined),
    fieldErrors: body?.errors,
    extras: extrasOf(body),
  });
}

export function networkError(): ApiError {
  return new ApiError({
    status: 0,
    slug: "network",
    title: "Can't reach the server",
    detail: "Check your connection and try again.",
  });
}
