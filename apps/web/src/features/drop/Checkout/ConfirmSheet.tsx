import { useRef, useState } from "react";
import { useNavigate } from "react-router";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import type { ConfirmationOut } from "@/lib/api";
import { formatTimeIST } from "@/lib/format";
import { useNow, useOnline } from "@/lib/hooks";
import { usePlaceOrder } from "../api";
import { CartBreakdown } from "../CartBreakdown";
import { formatCountdown, newIdempotencyKey } from "../domain";

interface Props {
  code: string;
  confirmation: ConfirmationOut;
  onClose: () => void;
}

const DEFINITE: Partial<Record<string, string>> = {
  "cart-changed":
    "The cart changed before we could place it. Nothing was ordered. Sync the cart and review again.",
  "confirmation-invalid": "This review expired or is out of date. Close it and review again.",
  "room-state-conflict": "The room changed. Close this and review again.",
};

/**
 * The only place an order is placed from. One Idempotency-Key per opened sheet; the button
 * disables on the first tap (synchronously, via a ref) so a double tap cannot send twice.
 */
export function ConfirmSheet({ code, confirmation, onClose }: Props) {
  const [key] = useState(newIdempotencyKey);
  const sent = useRef(false);
  const [submitted, setSubmitted] = useState(false);
  const place = usePlaceOrder(code);
  const nav = useNavigate();
  const online = useOnline();
  const now = useNow(1000);
  const s = confirmation.summary;
  const left = Math.max(0, Math.floor((Date.parse(confirmation.expires_at) - now) / 1000));
  const expired = left === 0;

  const err = isApiError(place.error) ? place.error : null;
  const definite = err !== null && err.status >= 400 && err.status < 500 && err.slug !== "network";
  const ambiguous = place.isError && !definite;

  function send() {
    if (sent.current) return;
    sent.current = true;
    setSubmitted(true);
    place.mutate(
      { token: confirmation.confirmation_token, key },
      {
        onSuccess: (out) => void nav(`/orders/${out.order_id}`),
        onError: (e) => {
          const api = isApiError(e) ? e : null;
          const id = api?.extraString("order_id");
          if (id && api?.is("placement-in-progress", "already-placed")) {
            void nav(`/orders/${id}`);
            return;
          }
          // Network or 5xx: the order may exist. Keep the key and let the user re-check.
          if (!api || api.status >= 500 || api.slug === "network") sent.current = false;
        },
      },
    );
  }

  return (
    <AlertDialog open onOpenChange={(o) => (!o && !submitted ? onClose() : undefined)}>
      <AlertDialogContent className="max-h-[88dvh] overflow-y-auto">
        <AlertDialogTitle>Review your order</AlertDialogTitle>
        <AlertDialogDescription>
          {s.restaurant_name} · {s.payment_method === "COD" ? "Cash on delivery" : "UPI"}
        </AlertDialogDescription>
        <div className="mt-3 space-y-3">
          <PoweredBySwiggy compact />
          <CartBreakdown items={s.items} pricing={s.pricing} coupon={s.coupon} />
          <div>
            <p className="text-sm font-bold text-ink">Estimated split</p>
            <ul className="text-sm text-ink-2">
              {s.shares_preview.map((p) => (
                <li key={p.member_id} className="flex justify-between gap-2">
                  <span>{p.display_name}</span>
                  <Money paise={p.amount_due_paise} />
                </li>
              ))}
            </ul>
          </div>
          <p className="text-sm text-ink-2">
            Pickup at {s.drop.pickup_point.name} around {formatTimeIST(s.drop.delivery_target)}.
          </p>
          {s.late_warning ? (
            <p role="alert" className="border border-ink/30 bg-brand-50 p-2 text-sm text-ink">
              Heads up: delivery may arrive after the break starts.
            </p>
          ) : null}
          <p className="text-sm text-ink-2">{s.cancel_note}</p>
          {s.payment_method === "UPI" ? (
            <p className="text-sm text-ink-2">
              You will pay on a Swiggy page next. The order is not placed until Swiggy confirms the
              payment.
            </p>
          ) : null}
          <p className="text-xs text-ink-2" aria-live="off">
            {expired
              ? "This review has expired."
              : `Valid for ${formatCountdown(left)} (until ${formatTimeIST(confirmation.expires_at)}).`}
          </p>

          {err && definite ? <InlineError error={err} override={DEFINITE[err.slug]} /> : null}
          {ambiguous ? (
            <div role="alert" className="space-y-2 border border-ink/30 bg-brand-50 p-3 text-sm">
              <p className="font-semibold text-ink">
                We couldn't confirm whether your order was placed.
              </p>
              <p className="text-ink-2">
                Don't place it again from another device. Check again: it is safe, it can't create a
                second order.
              </p>
              <Button onClick={send} disabled={!online}>
                Check again
              </Button>
            </div>
          ) : null}

          <div className="sticky -bottom-5 -mx-5 flex flex-wrap justify-end gap-2 border-t border-line bg-card px-5 py-3">
            <Button
              variant="secondary"
              onClick={onClose}
              disabled={submitted && !definite && !ambiguous}
            >
              {definite || expired ? "Close" : "Back"}
            </Button>
            {!definite ? (
              <Button
                disabled={submitted || expired || !online}
                aria-disabled={submitted || expired || !online}
                onClick={send}
              >
                {place.isPending
                  ? "Placing..."
                  : s.payment_method === "COD"
                    ? "Place order (cash on delivery)"
                    : "Place order and pay with UPI"}
              </Button>
            ) : null}
          </div>
          {!online ? (
            <p className="text-sm text-danger-text">You're offline. Reconnect to place.</p>
          ) : null}
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
