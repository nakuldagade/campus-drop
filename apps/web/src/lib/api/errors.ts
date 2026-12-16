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

  constructor(init: {
    status: number;
    slug: ProblemSlug;
    title: string;
    detail?: string | undefined;
    correlationId?: string | undefined;
    retryAfterSeconds?: number | undefined;
    fieldErrors?: ProblemFieldError[] | undefined;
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
  }

  is(...slugs: ProblemSlug[]): boolean {
    return slugs.includes(this.slug);
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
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
