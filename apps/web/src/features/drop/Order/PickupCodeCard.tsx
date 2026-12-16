import { Card } from "@/components/ui/card";
import type { OrderOut } from "@/lib/api";
import { formatTimeIST } from "@/lib/format";

/** The 4-digit code, only from PLACED. Show it to the marshal at the pickup point. */
export function PickupCodeCard({ order }: { order: OrderOut }) {
  const { code, point, drop } = order.pickup;
  return (
    <Card className="space-y-2 text-center" role="region" aria-label="Pickup code">
      <h2 className="text-lg text-ink">Your pickup code</h2>
      {code ? (
        <p
          data-testid="pickup-code"
          aria-label={`Pickup code ${code.split("").join(" ")}`}
          className="text-5xl font-bold tracking-[0.3em] text-ink"
        >
          {code}
        </p>
      ) : (
        <p className="text-sm text-ink-2">Your code isn't available. Ask the host.</p>
      )}
      <p className="text-sm text-ink-2">
        Show this to the marshal at {point.name} (gate {point.gate_number}) around{" "}
        {formatTimeIST(drop.delivery_target)}.
      </p>
    </Card>
  );
}
