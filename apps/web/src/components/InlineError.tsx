import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { isApiError } from "@/lib/api";

/** Compact error for a failed action. Prefers the server's detail; never a payload. */
export function InlineError({
  error,
  override,
  children,
}: {
  error: unknown;
  /** Friendlier copy for a known problem slug. */
  override?: string | undefined;
  /** An action, e.g. a link to the room that already exists. */
  children?: ReactNode;
}) {
  if (!error) return null;
  const api = isApiError(error) ? error : null;
  const text = override ?? api?.detail ?? api?.title ?? "Something went wrong. Please try again.";
  return (
    <div
      role="alert"
      className="flex items-start gap-2 border border-danger-text/40 bg-danger/10 p-3 text-sm text-ink"
    >
      <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-danger-text" />
      <div className="space-y-1">
        <p className="font-medium">{text}</p>
        {api?.correlationId ? (
          <p className="text-xs text-ink-2">Reference: {api.correlationId}</p>
        ) : null}
        {children}
      </div>
    </div>
  );
}
