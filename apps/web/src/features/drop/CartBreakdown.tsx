import { Money } from "@/components/Money";
import type { CartCoupon, CartPricing, SyncedCartItem } from "@/lib/api";

const BASIS_LABEL: Record<CartPricing["item_total_basis"], string> = {
  post_discount: "Item total (after discounts)",
  pre_discount: "Item total (before discounts)",
  unknown: "Item total",
};

export const SUGGESTED_COUPON_COPY = "Suggested by Swiggy, not applied";

/** Items, fees and to-pay exactly as Swiggy's cart reported them. Nothing is recomputed. */
export function CartBreakdown({
  items,
  pricing,
  coupon,
}: {
  items: SyncedCartItem[];
  pricing: CartPricing;
  coupon: CartCoupon | null;
}) {
  return (
    <div className="space-y-2" data-testid="cart-breakdown">
      <ul className="space-y-1 text-sm text-ink" aria-label="Items in the Swiggy cart">
        {items.map((i) => (
          <li key={i.menu_item_id} className="flex justify-between gap-2">
            <span>
              {i.quantity} × {i.name}
            </span>
            <Money paise={i.subtotal_paise} />
          </li>
        ))}
      </ul>
      <dl className="space-y-1 border-t border-line pt-2 text-sm text-ink">
        <div className="flex justify-between gap-2">
          <dt>{BASIS_LABEL[pricing.item_total_basis]}</dt>
          <dd>
            <Money paise={pricing.item_total_paise} />
          </dd>
        </div>
        {pricing.fees.map((f) => (
          <div key={f.key} className="flex justify-between gap-2">
            <dt>{f.label}</dt>
            <dd>
              <Money paise={f.amount_paise} />
            </dd>
          </div>
        ))}
        {coupon?.state === "applied" ? (
          <div className="flex justify-between gap-2 text-success-text">
            <dt>Coupon {coupon.code} applied</dt>
            <dd>
              <Money paise={-coupon.discount_paise} />
            </dd>
          </div>
        ) : null}
        <div className="flex justify-between gap-2 border-t border-line pt-2 text-base font-bold">
          <dt>To pay</dt>
          <dd data-testid="to-pay">
            <Money paise={pricing.to_pay_paise} />
          </dd>
        </div>
      </dl>
      {coupon?.state === "suggested" ? (
        <p data-testid="suggested-coupon" className="text-sm text-ink-2">
          {SUGGESTED_COUPON_COPY}: <strong>{coupon.code}</strong>. It has not reduced your total.
        </p>
      ) : null}
    </div>
  );
}
