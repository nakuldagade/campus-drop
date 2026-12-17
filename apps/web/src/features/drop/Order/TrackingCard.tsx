import { ExternalLink } from "lucide-react";
import { ErrorState } from "@/components/ErrorState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { ScooterRoad } from "@/components/ScooterRoad";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Card } from "@/components/ui/card";
import { linkButtonClass } from "@/components/ui/button";
import type { OrderOut, RoomStatus } from "@/lib/api";
import { formatTimeIST } from "@/lib/format";
import { useOnline } from "@/lib/hooks";
import { useTracking } from "../api";
import { safeHttpUrl } from "../domain";

const PROGRESS: Partial<Record<RoomStatus, number>> = { PLACED: 0.15, TRACKING: 0.55, AT_POINT: 1 };

/** Tracking via our API only; the interval is the server's, never under 10 s. */
export function TrackingCard({ order }: { order: OrderOut }) {
  const trackable = ["PLACED", "TRACKING", "AT_POINT"].includes(order.room_status);
  const track = useTracking(order.id, trackable);
  const online = useOnline();
  const t = track.data;
  const status = t?.swiggy_status_text ?? order.swiggy_status_text;
  const eta = t?.eta_text ?? order.eta_text;
  const url = safeHttpUrl(t?.track_url);

  return (
    <Card className="space-y-3" role="region" aria-label="Tracking">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg text-ink">Tracking</h2>
        <PoweredBySwiggy compact />
      </div>
      <ScooterRoad progress={PROGRESS[t?.room_status ?? order.room_status] ?? 0.15} />
      {track.isPending && trackable ? (
        <LoadingRegion label="Loading tracking">
          <Skeleton className="h-6 w-2/3" />
        </LoadingRegion>
      ) : track.isError && !t ? (
        <ErrorState error={track.error} onRetry={() => void track.refetch()} />
      ) : (
        <div className="space-y-1">
          <p data-testid="swiggy-status" className="text-base font-semibold text-ink">
            {status ?? "Waiting for the first update from Swiggy."}
          </p>
          {eta ? <p className="text-sm text-ink">Estimated arrival: {eta}</p> : null}
          {t ? (
            <p className="text-xs text-ink-2">
              Updated {formatTimeIST(t.fetched_at)}. Refreshes about every{" "}
              {Math.round(t.next_poll_after_ms / 1000)} seconds.
            </p>
          ) : null}
        </div>
      )}
      {!online ? (
        <p role="status" className="text-sm text-danger-text">
          You're offline. Showing the last update.
        </p>
      ) : null}
      {track.isError && t ? (
        <p role="status" className="text-sm text-ink-2">
          Couldn't refresh just now. We'll try again.
        </p>
      ) : null}
      {url ? (
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          className={linkButtonClass("secondary")}
        >
          Open in Swiggy
          <ExternalLink aria-hidden="true" className="size-4" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      ) : null}
    </Card>
  );
}
