import { Ticket } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import type { Coupon, PaymentMethod, RoomState } from "@/lib/api";
import { useApplyCoupon, useCoupons } from "../api";
import { SUGGESTED_COUPON_COPY } from "../CartBreakdown";

/**
 * Coupons for the chosen payment method. A suggested coupon (discount 0) is never shown as
 * applied. Under COD only coupons Swiggy says are valid for COD are listed.
 */
export function CouponPicker({ room, method }: { room: RoomState; method: PaymentMethod }) {
  const coupons = useCoupons(room.code, method, true, room.version);
  const apply = useApplyCoupon(room.code);
  const current = room.synced_cart?.coupon ?? null;

  return (
    <section aria-labelledby="coupon-title" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="coupon-title" className="text-lg text-ink">
          Coupons
        </h2>
        <PoweredBySwiggy compact />
      </div>
      {current?.state === "applied" ? (
        <div className="flex items-center justify-between gap-2 border border-success-text/40 bg-success/10 p-3">
          <p className="text-sm text-ink">
            <strong>{current.code}</strong> applied, saving <Money paise={current.discount_paise} />
          </p>
          <Button
            variant="secondary"
            disabled={apply.isPending}
            onClick={() => apply.mutate({ coupon: null, method })}
          >
            Remove
          </Button>
        </div>
      ) : null}
      {current?.state === "suggested" ? (
        <p className="text-sm text-ink-2">
          {SUGGESTED_COUPON_COPY}: <strong>{current.code}</strong>.
        </p>
      ) : null}

      {coupons.isPending ? (
        <LoadingRegion label="Loading coupons">
          <Skeleton className="h-16 w-full" />
        </LoadingRegion>
      ) : coupons.isError ? (
        <ErrorState error={coupons.error} onRetry={() => void coupons.refetch()} />
      ) : coupons.data.coupons.length === 0 ? (
        <EmptyState
          icon={Ticket}
          title="No coupons for this cart"
          description="Swiggy has none to offer right now."
        />
      ) : (
        <ul className="space-y-2" aria-label="Coupons">
          {coupons.data.coupons.map((c: Coupon) => {
            const isBest = coupons.data.best?.code === c.code;
            const codOk = method === "COD" && c.valid_for?.includes("COD");
            const applied = current?.state === "applied" && current.code === c.code;
            return (
              <li key={c.code} className="space-y-1 border border-line bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-ink">
                      {c.code}
                      {isBest ? (
                        <span className="ml-2 bg-brand-50 px-1.5 py-0.5 text-xs font-bold text-brand-text">
                          Best discount
                        </span>
                      ) : null}
                    </p>
                    <p className="text-sm text-ink">{c.title}</p>
                    {c.description ? <p className="text-sm text-ink-2">{c.description}</p> : null}
                    {c.discount_paise !== null ? (
                      <p className="text-sm text-ink-2">
                        Saves <Money paise={c.discount_paise} />
                      </p>
                    ) : null}
                    {codOk ? (
                      <p className="text-xs font-semibold text-success-text">
                        Works with cash on delivery
                      </p>
                    ) : null}
                    {!c.applicable ? (
                      <p className="text-xs font-semibold text-danger-text">
                        Not applicable to this cart
                      </p>
                    ) : null}
                  </div>
                  <Button
                    variant="secondary"
                    disabled={!c.applicable || applied || apply.isPending}
                    aria-label={`${applied ? "Applied" : "Apply"} ${c.code}`}
                    onClick={() => apply.mutate({ coupon: c.code, method })}
                  >
                    {applied ? "Applied" : "Apply"}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {method === "COD" && coupons.data && coupons.data.hidden_for_cod > 0 ? (
        <p className="text-sm text-ink-2">
          {coupons.data.hidden_for_cod} coupon{coupons.data.hidden_for_cod === 1 ? "" : "s"} hidden:
          not confirmed to work with cash on delivery.
        </p>
      ) : null}
      <InlineError error={apply.error} />
    </section>
  );
}
