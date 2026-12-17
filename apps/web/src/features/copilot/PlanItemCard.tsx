import { Link } from "react-router";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { VegMarker } from "@/components/VegMarker";
import type { PlanItemOut, SwapPreference } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { useSwap } from "./api";
import { DAY_NAMES, DIET_LABEL_COPY, errorCopy } from "./domain";
import { ScheduleLunchDialog } from "./ScheduleLunchDialog";

interface Props {
  planId: string;
  item: PlanItemOut;
  turnsUsedUp: boolean;
  onError: (e: unknown) => void;
}

export function PlanItemCard({ planId, item, turnsUsedUp, onError }: Props) {
  const swap = useSwap(planId);
  const online = useOnline();
  const what = `${DAY_NAMES[item.day]} ${item.slot}`;
  const run = (preference: SwapPreference) =>
    swap.mutate({ itemId: item.id, preference }, { onError });
  const blocked = !online || turnsUsedUp || swap.isPending;

  return (
    <Card className="space-y-2" data-testid="plan-item">
      <p className="text-xs font-bold uppercase text-ink-2">{item.slot}</p>
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2">
          <VegMarker isVeg={item.is_veg} className="mt-1" />
          <div>
            <p className="font-semibold text-ink">{item.name}</p>
            <p className="text-sm text-ink-2">{item.restaurant.name}</p>
          </div>
        </div>
        <Money paise={item.price_paise} className="font-bold text-ink" />
      </div>
      <ul className="flex flex-wrap gap-2 empty:hidden" aria-label="Diet notes">
        {item.diet_labels.map((l) =>
          l === "veg" ? null : (
            <li key={l} className="bg-brand-50 px-2 py-0.5 text-xs font-semibold text-ink">
              {DIET_LABEL_COPY[l]}
            </li>
          ),
        )}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          disabled={blocked}
          aria-label={`Swap ${what}`}
          onClick={() => run("any")}
        >
          {swap.isPending ? "Swapping..." : "Swap"}
        </Button>
        <Button
          variant="ghost"
          disabled={blocked}
          aria-label={`Cheaper option for ${what}`}
          onClick={() => run("cheaper")}
        >
          Cheaper
        </Button>
      </div>
      <InlineError error={swap.error} override={errorCopy(swap.error)} />
      {item.scheduled_room_code ? (
        <p className="text-sm text-ink">
          Added to your {DAY_NAMES[item.day]} drop room.{" "}
          <Link
            to={`/r/${item.scheduled_room_code}`}
            className="inline-flex min-h-11 items-center font-semibold text-brand-text underline"
          >
            Open room {item.scheduled_room_code}
          </Link>
        </p>
      ) : item.can_schedule ? (
        <ScheduleLunchDialog planId={planId} item={item} />
      ) : item.slot === "lunch" ? (
        <p className="text-sm text-ink-2">No open drop for this day right now.</p>
      ) : null}
    </Card>
  );
}
