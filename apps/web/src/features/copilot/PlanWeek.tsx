import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Card } from "@/components/ui/card";
import type { PlanOut } from "@/lib/api";
import { formatDateIST } from "@/lib/format";
import { DAY_NAMES } from "./domain";
import { PlanItemCard } from "./PlanItemCard";

/** All amounts are the API's own figures; only the bar width is derived here. */
function SpendMeter({ plan }: { plan: PlanOut }) {
  const pct = Math.min(100, Math.round((plan.total_paise / plan.budget_paise) * 100));
  return (
    <Card className="space-y-2" data-testid="spend-meter">
      <h2 className="text-lg text-ink">Spend this week</h2>
      <div
        role="progressbar"
        aria-label="Planned share of budget"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        className="h-3 bg-ink/10"
      >
        <div className="h-full bg-brand" style={{ width: `${pct}%` }} />
      </div>
      <dl className="grid grid-cols-2 gap-1 text-sm text-ink">
        <dt>Planned</dt>
        <dd className="text-right font-bold">
          <Money paise={plan.total_paise} />
        </dd>
        <dt>Budget</dt>
        <dd className="text-right">
          <Money paise={plan.budget_paise} />
        </dd>
        <dt>Left</dt>
        <dd className="text-right">
          <Money paise={plan.remaining_paise} />
        </dd>
        <dt>Ordered in drops</dt>
        <dd className="text-right">
          <Money paise={plan.spend.ordered_paise} />
        </dd>
      </dl>
    </Card>
  );
}

interface Props {
  plan: PlanOut;
  turnsUsedUp: boolean;
  onError: (e: unknown) => void;
}

export function PlanWeek({ plan, turnsUsedUp, onError }: Props) {
  return (
    <section aria-label="Your week" className="space-y-3">
      <h2 className="text-xl text-ink">
        Week of {formatDateIST(`${plan.week_start}T00:00:00+05:30`)}
      </h2>
      {plan.mode === "fallback" ? (
        <p role="status" className="border border-line bg-brand-50 p-3 text-sm text-ink">
          The AI assistant was not available, so this plan was built without it. Your budget and
          diet rules still apply.
        </p>
      ) : null}
      <SpendMeter plan={plan} />
      {plan.explanation ? <p className="text-sm text-ink">{plan.explanation}</p> : null}
      <PoweredBySwiggy compact />
      <p className="text-sm text-ink-2">{plan.notes.price}</p>
      <p className="text-sm text-ink-2">{plan.notes.diet}</p>
      {plan.days.map((d) =>
        d.slots.length ? (
          <div key={d.day} className="space-y-2">
            <h3 className="text-base font-bold text-ink">{DAY_NAMES[d.day]}</h3>
            {d.slots.map(({ slot, item }) =>
              item ? (
                <PlanItemCard
                  // A swap changes the item, so card state (errors, dialog) starts fresh.
                  key={`${slot}-${item.menu_item_id}`}
                  planId={plan.id}
                  item={item}
                  turnsUsedUp={turnsUsedUp}
                  onError={onError}
                />
              ) : (
                <p key={slot} className="text-sm text-ink-2">
                  No {slot} planned.
                </p>
              ),
            )}
          </div>
        ) : null,
      )}
    </section>
  );
}
