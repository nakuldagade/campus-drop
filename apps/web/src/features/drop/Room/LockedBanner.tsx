import { Lock } from "lucide-react";
import type { RoomStatus } from "@/lib/api";
import { ORDER_STATUS_COPY } from "../domain";

const SHOW: RoomStatus[] = [
  "LOCKED",
  "SYNCED",
  "AWAITING_CONFIRM",
  "CART_CHANGED",
  "FAILED",
  "CANCELLED",
  "PLACING",
];

/** Explains why items can no longer be changed. */
export function LockedBanner({ status }: { status: RoomStatus }) {
  if (!SHOW.includes(status)) return null;
  const copy = ORDER_STATUS_COPY[status];
  return (
    <div
      role="status"
      data-testid="locked-banner"
      className="flex items-start gap-2 border border-ink/30 bg-brand-50 p-3"
    >
      <Lock aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-brand-text" />
      <div>
        <p className="font-semibold text-ink">{copy.title}</p>
        <p className="text-sm text-ink-2">
          {status === "LOCKED" ? "Items can no longer be changed. " : ""}
          {copy.body}
        </p>
      </div>
    </div>
  );
}
