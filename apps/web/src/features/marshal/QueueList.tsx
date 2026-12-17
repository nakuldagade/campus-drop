import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { PackageCheck } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { NeedsSwiggyLabel } from "@/components/NeedsSwiggyLabel";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { STATUS_LABEL } from "../drop/domain";
import { formatTimeIST } from "@/lib/format";
import { useMarshalQueue } from "../drop/api";

/** Orders for the current drop. Short refs and first names only: no codes, phones or addresses. */
export function QueueList() {
  const q = useMarshalQueue();
  if (q.isPending)
    return (
      <LoadingRegion label="Loading the queue">
        <Skeleton className="h-14 w-full" />
        <Skeleton className="mt-2 h-14 w-full" />
      </LoadingRegion>
    );
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const { orders, counts, batching, drop } = q.data;
  return (
    <section aria-labelledby="queue-title" className="space-y-3">
      <h2 id="queue-title" className="text-lg text-ink">
        Queue
      </h2>
      <p className="text-sm text-ink-2" data-testid="queue-counts">
        {counts.placed} placed · {counts.at_point} at the point · {counts.handed_over} handed over
      </p>
      <NeedsSwiggyLabel what="Rider batching" label={batching.label} />
      {orders.length === 0 ? (
        <EmptyState
          icon={PackageCheck}
          title={drop ? "No orders yet" : "No drop right now"}
          description="Placed orders appear here. This list refreshes every 10 seconds."
        />
      ) : (
        <ul className="space-y-2" aria-label="Orders">
          {orders.map((o) => (
            <li
              key={o.order_id}
              data-testid="queue-row"
              className="flex items-start justify-between gap-2 border border-line bg-card p-3"
            >
              <div>
                <p className="font-semibold text-ink">
                  {o.short_ref} · {o.host_first_name}
                </p>
                <p className="text-sm text-ink-2">
                  {o.member_count} {o.member_count === 1 ? "person" : "people"} · {o.item_count}{" "}
                  {o.item_count === 1 ? "item" : "items"} · placed {formatTimeIST(o.placed_at)}
                </p>
                {o.eta_text ? <p className="text-sm text-ink-2">ETA {o.eta_text}</p> : null}
              </div>
              <span className="border border-ink/40 px-2 py-0.5 text-xs font-semibold text-ink">
                {STATUS_LABEL[o.room_status]}
              </span>
            </li>
          ))}
        </ul>
      )}
      {orders.some((o) => o.eta_text) ? <PoweredBySwiggy compact /> : null}
    </section>
  );
}
