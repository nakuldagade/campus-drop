import { CheckCircle2, Circle, Clock } from "lucide-react";
import { ErrorState } from "@/components/ErrorState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { SplitEntryStatus } from "@/lib/api";
import { useMarkPaid, useSplit } from "../api";
import { safeUpiLink } from "../domain";

const STATUS: Record<SplitEntryStatus, { label: string; icon: typeof Circle }> = {
  due: { label: "Due", icon: Circle },
  marked_paid: { label: "Marked paid", icon: Clock },
  confirmed: { label: "Confirmed", icon: CheckCircle2 },
};

/** Who owes the host what. Campus Drop never moves money. */
export function SplitLedger({
  orderId,
  isHost,
  myMemberId,
}: {
  orderId: string;
  isHost: boolean;
  myMemberId: string | null;
}) {
  const split = useSplit(orderId, true);
  const mark = useMarkPaid(orderId);

  return (
    <Card className="space-y-3" role="region" aria-label="Split">
      <h2 className="text-lg text-ink">Split</h2>
      {split.isPending ? (
        <LoadingRegion label="Loading the split">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="mt-2 h-12 w-full" />
        </LoadingRegion>
      ) : split.isError ? (
        <ErrorState error={split.error} onRetry={() => void split.refetch()} />
      ) : (
        <>
          <p className="flex justify-between text-sm text-ink">
            <span>Total to pay</span>
            <Money paise={split.data.to_pay_paise} />
          </p>
          <ul className="space-y-2">
            {split.data.entries.map((e) => {
              const { label, icon: Icon } = STATUS[e.status];
              const mine = e.member_id === myMemberId;
              const link = safeUpiLink(e.upi_link);
              return (
                <li
                  key={e.member_id}
                  data-testid="split-entry"
                  className="space-y-1 border border-line p-3"
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="font-semibold text-ink">
                      {e.display_name}
                      {e.is_host ? " (host)" : ""}
                      {mine ? " (you)" : ""}
                    </p>
                    <p className="font-bold text-ink">
                      <Money paise={e.amount_due_paise} />
                    </p>
                  </div>
                  <p className="text-xs text-ink-2">
                    Items <Money paise={e.items_subtotal_paise} /> · Fees and discounts share{" "}
                    <Money paise={e.extras_share_signed_paise} />
                  </p>
                  <p className="flex items-center gap-1 text-sm font-medium text-ink">
                    <Icon aria-hidden="true" className="size-4" />
                    {label}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {mine && !e.is_host && e.status === "due" ? (
                      <Button
                        variant="secondary"
                        disabled={mark.isPending}
                        onClick={() => mark.mutate(e.member_id)}
                      >
                        I've paid the host
                      </Button>
                    ) : null}
                    {mine && !e.is_host && link && e.status !== "confirmed" ? (
                      <a href={link} className={linkButtonClass("secondary")}>
                        Pay the host in a UPI app
                      </a>
                    ) : null}
                    {isHost && !e.is_host && e.status !== "confirmed" ? (
                      <Button
                        variant="secondary"
                        disabled={mark.isPending}
                        aria-label={`Confirm received from ${e.display_name}`}
                        onClick={() => mark.mutate(e.member_id)}
                      >
                        Confirm received
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="text-sm text-ink-2">{split.data.note}</p>
          <InlineError error={mark.error} />
        </>
      )}
    </Card>
  );
}
