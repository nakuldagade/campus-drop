import { LoaderCircle } from "lucide-react";

/** Placement outcome unknown (room is PLACING). Never invites a second attempt. */
export function CheckingNotice() {
  return (
    <div
      role="status"
      data-testid="checking-notice"
      className="space-y-1 border border-ink/30 bg-brand-50 p-4"
    >
      <p className="flex items-center gap-2 text-lg font-semibold text-ink">
        <LoaderCircle
          aria-hidden="true"
          className="size-5 animate-spin motion-reduce:animate-none"
        />
        We're checking your order with Swiggy
      </p>
      <p className="text-sm text-ink-2">
        Don't place it again. This page updates by itself. If nothing changes in a few minutes,
        check your orders in the Swiggy app.
      </p>
    </div>
  );
}
