import { Clock, MapPin, Users } from "lucide-react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { NeedsSwiggyLabel } from "@/components/NeedsSwiggyLabel";
import { ScooterRoad } from "@/components/ScooterRoad";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Card } from "@/components/ui/card";
import { linkButtonClass } from "@/components/ui/button";
import type { DropSummary } from "@/lib/api";
import { formatClock, formatTimeIST } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { useCampusToday } from "./api";
import { formatCountdown } from "./domain";

const WINDOW_MS = 95 * 60_000;

/** Pure: how far along the road the scooter is, from the order window opening to delivery. */
export function dropProgress(drop: DropSummary, nowMs: number): number {
  const end = Date.parse(drop.delivery_target);
  return Math.min(1, Math.max(0, (nowMs - (end - WINDOW_MS)) / WINDOW_MS));
}

const PHASE_COPY: Record<DropSummary["phase"], string> = {
  open: "Orders are open",
  locked: "Orders are closed. Delivery is being arranged",
  delivering: "Delivery window",
  closed: "This drop has ended",
  cancelled: "This drop was cancelled",
};

export function DropTimeline({ drop, nowMs }: { drop: DropSummary; nowMs: number }) {
  const left = Math.max(0, Math.floor((Date.parse(drop.cutoff_at) - nowMs) / 1000));
  const demo = drop.sections.some((s) => s.is_demo);
  return (
    <Card className="space-y-3" role="region" aria-label="Your drop">
      <ScooterRoad progress={dropProgress(drop, nowMs)} />
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-lg text-ink">Break at {formatClock(drop.break_start)}</h2>
          <p className="text-sm text-ink-2">
            Delivery at {formatTimeIST(drop.delivery_target)} ·{" "}
            {drop.sections.map((s) => s.code).join(", ")}
          </p>
        </div>
        {demo ? (
          <span className="border border-ink/40 px-2 py-0.5 text-xs font-semibold text-ink-2">
            Demo data
          </span>
        ) : null}
      </div>
      <p className="flex items-center gap-2 text-ink">
        <Clock aria-hidden="true" className="size-5 text-brand-text" />
        <span>{PHASE_COPY[drop.phase]}</span>
      </p>
      {drop.phase === "open" ? (
        <p data-testid="cutoff-countdown" className="text-2xl font-bold tabular-nums text-ink">
          <span className="sr-only">Orders close in </span>
          {formatCountdown(left)}
          <span className="ml-2 text-sm font-medium text-ink-2">
            until cut-off at {formatTimeIST(drop.cutoff_at)}
          </span>
        </p>
      ) : null}
      <ul className="space-y-1 text-sm text-ink-2" aria-label="Pooling">
        <li className="flex items-center gap-2">
          <Users aria-hidden="true" className="size-4" />
          <span data-testid="pooling-count">
            {drop.open_room_count} open {drop.open_room_count === 1 ? "room" : "rooms"} ·{" "}
            {drop.placed_order_count} {drop.placed_order_count === 1 ? "order" : "orders"} placed
          </span>
        </li>
        <li className="flex items-center gap-2">
          <MapPin aria-hidden="true" className="size-4" />
          Pickup: {drop.pickup_point.name}
        </li>
      </ul>
      <NeedsSwiggyLabel what="Rider batching" label={drop.batching.label} />
      <div className="flex flex-wrap gap-2">
        {drop.phase === "open" ? (
          <Link to="/drop/new" className={linkButtonClass("primary")}>
            Start a room
          </Link>
        ) : null}
        <Link to="/drop" className={linkButtonClass("secondary")}>
          My rooms
        </Link>
      </div>
    </Card>
  );
}

export function HomeDrops() {
  const today = useCampusToday();
  const now = useNow(1000);

  if (today.isPending) {
    return (
      <LoadingRegion label="Loading today's drop">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="mt-3 h-6 w-2/3" />
        <Skeleton className="mt-3 h-11 w-full" />
      </LoadingRegion>
    );
  }
  if (today.isError) return <ErrorState error={today.error} onRetry={() => void today.refetch()} />;

  const { my_drop: mine, campus, drops } = today.data;
  if (!campus) {
    return (
      <Card>
        <EmptyState
          title="Choose your section"
          description="Add your section in Profile so we know your break time."
          action={
            <Link to="/profile" className={linkButtonClass("primary")}>
              Go to Profile
            </Link>
          }
        />
      </Card>
    );
  }
  if (!mine) {
    return (
      <Card>
        <EmptyState
          title="No break for your section today"
          description={
            today.data.has_breaks_today
              ? "Your section has no break slot today."
              : "No drops are scheduled today."
          }
        />
      </Card>
    );
  }
  const others = drops.filter((d) => d.id !== mine.id);
  return (
    <div className="space-y-3">
      <DropTimeline drop={mine} nowMs={now} />
      {others.length > 0 ? (
        <Card className="space-y-1">
          <h2 className="text-base text-ink">Other drops today</h2>
          <ul className="text-sm text-ink-2">
            {others.map((d) => (
              <li key={d.id}>
                {formatClock(d.break_start)} · {d.open_room_count} open · {d.placed_order_count}{" "}
                placed
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}
