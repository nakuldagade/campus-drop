import { PackageCheck, ShieldAlert } from "lucide-react";
import { useState, type FormEvent } from "react";
import { EmptyState } from "@/components/EmptyState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { isApiError } from "@/lib/api";
import { formatDateTimeIST } from "@/lib/format";
import { useOnline } from "@/lib/hooks";
import { useMe } from "../../auth/hooks";
import { useFestHandover, useFestQueue, useVendors } from "../api";
import { festErrorCopy } from "../domain";
import { PageHeader } from "../PageHeader";
import { QueryView } from "../QueryView";

const LAST_SLOT = "cd-fest-queue-slot";

interface Saved {
  id: string;
  label: string;
}

function lastSlot(): Saved | null {
  try {
    return JSON.parse(localStorage.getItem(LAST_SLOT) ?? "null") as Saved | null;
  } catch {
    return null;
  }
}

function handoverCopy(e: unknown): string | undefined {
  if (!isApiError(e)) return undefined;
  if (e.slug === "pickup-code-invalid") {
    const left = e.extraNumber("attempts_remaining");
    return `No pre-order in this slot matches that code.${left !== undefined ? ` ${left} attempts left.` : ""}`;
  }
  if (e.slug === "pickup-attempts-exceeded") return "Too many wrong codes. Try again later.";
  if (e.slug === "already-handed-over") return "That pre-order was already collected.";
  return festErrorCopy(e);
}

/** The API allows marshals and admins here. */
export function FestQueuePage() {
  const me = useMe();
  const allowed = me.data?.roles.some((r) => r === "marshal" || r === "admin") ?? false;
  if (me.isPending)
    return (
      <LoadingRegion label="Loading">
        <Skeleton className="m-4 h-24" />
      </LoadingRegion>
    );
  if (!allowed)
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Marshals only"
        description="The fest queue is for pickup marshals. Ask an admin to give you the role."
      />
    );
  return <Queue />;
}

function Queue() {
  const vendors = useVendors();
  const online = useOnline();
  const [saved, setSaved] = useState(lastSlot);
  const [code, setCode] = useState("");
  const slotId = saved?.id ?? "";
  const queue = useFestQueue(slotId);
  const handover = useFestHandover(slotId);

  // The API lists only slots that have not started, so the chosen one is remembered.
  const options = (vendors.data?.slots ?? []).map((s) => ({
    id: s.id,
    label: `${formatDateTimeIST(s.starts_at)} · ${s.pickup_point.name}`,
  }));
  if (saved && !options.some((o) => o.id === saved.id)) options.unshift(saved);

  function choose(id: string) {
    const next = options.find((o) => o.id === id) ?? null;
    handover.reset();
    setSaved(next);
    localStorage.setItem(LAST_SLOT, JSON.stringify(next));
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (code.length === 4) handover.mutate(code, { onSettled: () => setCode("") });
  }

  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Fest pre-orders" />
      <p className="text-sm text-ink-2">Fest food court. Not Swiggy orders.</p>
      <div className="space-y-1.5">
        <Label htmlFor="queue-slot">Pickup slot</Label>
        <select
          id="queue-slot"
          className="min-h-11 w-full border border-ink/50 bg-card px-3 text-ink"
          value={slotId}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="">Choose a slot</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
      {vendors.isError ? (
        <InlineError error={vendors.error}>
          <Button variant="secondary" onClick={() => void vendors.refetch()}>
            Try again
          </Button>
        </InlineError>
      ) : null}
      <form onSubmit={submit} className="space-y-2">
        <Field
          label="4-digit pickup code"
          inputMode="numeric"
          autoComplete="off"
          value={code}
          onChange={(e) => {
            handover.reset();
            setCode(e.target.value.replace(/\D/g, "").slice(0, 4));
          }}
        />
        <Button
          type="submit"
          block
          disabled={!online || !slotId || code.length !== 4 || handover.isPending}
        >
          {handover.isPending ? "Checking..." : "Hand over"}
        </Button>
      </form>
      <InlineError error={handover.error} override={handoverCopy(handover.error)} />
      {handover.data ? (
        <p role="status" className="border border-success-text/40 bg-success/10 p-3 text-ink">
          Handed over to {handover.data.first_name}
        </p>
      ) : null}
      {slotId ? (
        <QueryView query={queue} label="Loading the queue">
          {({ preorders, counts }) => (
            <section aria-label="Queue" className="space-y-2">
              <p className="text-sm text-ink-2" data-testid="queue-counts">
                {counts.placed} waiting · {counts.collected} collected
              </p>
              {preorders.length === 0 ? (
                <EmptyState icon={PackageCheck} title="No pre-orders for this slot" />
              ) : (
                <ul className="space-y-2">
                  {preorders.map((p) => (
                    <li
                      key={p.preorder_id}
                      className="flex justify-between gap-2 border border-line bg-card p-3"
                    >
                      <div>
                        <p className="font-semibold text-ink">{p.first_name}</p>
                        <p className="text-sm text-ink-2">
                          {p.vendor_name} · {p.item_count} {p.item_count === 1 ? "item" : "items"} ·{" "}
                          <Money paise={p.total_paise} />
                        </p>
                      </div>
                      <span className="text-sm font-semibold text-ink">
                        {p.status === "collected" ? "Collected" : "Waiting"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </QueryView>
      ) : null}
    </div>
  );
}
