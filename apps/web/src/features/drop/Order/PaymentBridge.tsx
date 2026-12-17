import { ExternalLink } from "lucide-react";
import { useCountdown } from "@/lib/hooks";
import { InlineError } from "@/components/InlineError";
import { Button, linkButtonClass } from "@/components/ui/button";
import type { OrderOut } from "@/lib/api";
import { usePaymentStatus } from "../api";
import { NOT_PLACED_NOTE, PAYMENT_COPY, safeHttpUrl } from "../domain";

const RECHECK_COOLDOWN_S = 30;

/**
 * UPI payment on a Swiggy page. Polls exactly when the server says (never under 5 s) and never
 * shows the order as placed until the server moves the room to PLACED.
 */
export function PaymentBridge({ order }: { order: OrderOut }) {
  const live = order.is_host && order.room_status === "PENDING_PAYMENT";
  const status = usePaymentStatus(order.id, live);
  const [cooldown, startCooldown] = useCountdown(0);
  const payment = status.data?.payment ?? order.payment;

  if (!order.is_host)
    return (
      <div role="status" className="space-y-1 border border-line bg-card p-4">
        <p className="font-semibold text-ink">The host is paying by UPI</p>
        <p className="text-sm text-ink-2">{NOT_PLACED_NOTE}</p>
      </div>
    );
  if (!payment)
    return (
      <div role="status" className="space-y-1 border border-line bg-card p-4">
        <p className="font-semibold text-ink">Waiting for payment</p>
        <p className="text-sm text-ink-2">{NOT_PLACED_NOTE}</p>
      </div>
    );

  const url = safeHttpUrl(payment.bridge_url);
  const pending = payment.state === "pending";
  const unresolved = payment.state === "unresolved";
  return (
    <div className="space-y-3 border border-line bg-card p-4" data-testid="payment-bridge">
      <p role="status" className="text-lg font-semibold text-ink">
        {payment.message || PAYMENT_COPY[payment.state]}
      </p>
      {pending || unresolved ? <p className="text-sm text-ink-2">{NOT_PLACED_NOTE}</p> : null}
      {pending ? (
        url ? (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className={linkButtonClass("primary", true)}
          >
            Open the payment page
            <ExternalLink aria-hidden="true" className="size-4" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        ) : (
          <p className="font-medium text-ink">Open the Swiggy app to pay.</p>
        )
      ) : null}
      {pending ? (
        <p className="text-sm text-ink-2">We check every few seconds. Don't pay twice.</p>
      ) : null}
      {unresolved ? (
        <Button
          variant="secondary"
          disabled={cooldown > 0 || status.isFetching}
          onClick={() => {
            startCooldown(RECHECK_COOLDOWN_S);
            void status.refetch();
          }}
        >
          {cooldown > 0 ? `Check again in ${cooldown}s` : "Check again"}
        </Button>
      ) : null}
      {status.isError ? (
        <InlineError error={status.error} override="Can't reach the server. We'll keep trying." />
      ) : null}
    </div>
  );
}
