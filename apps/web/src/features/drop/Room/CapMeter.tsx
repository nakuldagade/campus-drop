import { CircleAlert, CircleCheck, OctagonX } from "lucide-react";
import { Money } from "@/components/Money";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { capStateFromRatio } from "../domain";

interface Props {
  /** Server estimate: items_total_paise, cap_paise and cap_ratio_bp. Never computed here. */
  itemsTotalPaise: number;
  capPaise: number;
  ratioBp: number;
  /** Total a just-rejected add would have made. The meter keeps showing the real total. */
  rejectedTotalPaise?: number | undefined;
  /** Shown when the state is blocked and the viewer can split into a second room. */
  onSplit?: (() => void) | undefined;
}

const TONE = {
  ok: { icon: CircleCheck, bar: "bg-success-text", text: "text-ink-2" },
  warn: { icon: CircleAlert, bar: "bg-brand", text: "text-ink" },
  blocked: { icon: OctagonX, bar: "bg-danger-text", text: "text-danger-text" },
} as const;

/** Warns at 80 % or more of the cap and blocks above 100 % (our policy; see ADR 0015). */
export function CapMeter({
  itemsTotalPaise,
  capPaise,
  ratioBp,
  rejectedTotalPaise,
  onSplit,
}: Props) {
  const state = rejectedTotalPaise ? "blocked" : capStateFromRatio(ratioBp);
  const { icon: Icon, bar, text } = TONE[state];
  const width = Math.min(100, Math.round(ratioBp / 100));
  return (
    <div data-testid="cap-meter" data-state={state} className="space-y-2">
      <div
        role="meter"
        aria-label="Room total against the cap"
        aria-valuemin={0}
        aria-valuemax={capPaise}
        aria-valuenow={Math.min(itemsTotalPaise, capPaise)}
        aria-valuetext={`${Math.round(ratioBp / 100)} percent of the cap`}
        className="h-3 w-full border border-ink/40 bg-card"
      >
        <div className={cn("h-full", bar)} style={{ width: `${width}%` }} />
      </div>
      <p className={cn("flex items-start gap-2 text-sm font-medium", text)}>
        <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>
          <Money paise={itemsTotalPaise} /> of <Money paise={capPaise} /> (menu prices)
          {state === "warn" ? ". Close to the limit. Delivery fees are added at checkout." : null}
          {rejectedTotalPaise ? (
            <>
              . Not added: it would make <Money paise={rejectedTotalPaise} />, over the limit.
              Remove items or split into a second room.
            </>
          ) : state === "blocked" ? (
            ". Over the limit, so nothing more can be added. Remove items or split into a second room."
          ) : null}
        </span>
      </p>
      {state === "blocked" && onSplit ? (
        <Button variant="secondary" onClick={onSplit}>
          Split into a second room
        </Button>
      ) : null}
    </div>
  );
}
