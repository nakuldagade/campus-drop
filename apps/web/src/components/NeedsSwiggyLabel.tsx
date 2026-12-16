import { PlugZap } from "lucide-react";
import { cn } from "@/lib/utils";

export const DISPATCH_LABEL = "Requires Swiggy dispatch integration";

/**
 * Marks a capability that only Swiggy can provide (rider batching, scheduled delivery, ...).
 * We label it instead of faking it; see docs/swiggy-dependencies.md.
 */
export function NeedsSwiggyLabel({
  label = DISPATCH_LABEL,
  what,
  className,
}: {
  label?: string;
  /** What is not available, e.g. "Rider batching". */
  what?: string;
  className?: string;
}) {
  return (
    <p
      data-testid="needs-swiggy"
      className={cn(
        "inline-flex items-center gap-1.5 border border-dashed border-ink/40 px-2 py-1 text-xs font-medium text-ink-2",
        className,
      )}
    >
      <PlugZap aria-hidden="true" className="size-3.5" />
      {what ? <span className="font-semibold">{what}: </span> : null}
      {label}
    </p>
  );
}
