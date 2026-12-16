import { Minus, Plus } from "lucide-react";
import { Money } from "@/components/Money";
import { VegMarker } from "@/components/VegMarker";
import { Button } from "@/components/ui/button";
import type { MenuItemOut } from "@/lib/api";

const MAX_QTY = 20;

export function unavailableReason(item: MenuItemOut): string | null {
  if (item.orderable) return null;
  if (!item.in_stock) return "Out of stock";
  if (item.customisable) return "Customise in a later version";
  return "Not available";
}

interface Props {
  item: MenuItemOut;
  qty: number;
  onChange: (qty: number) => void;
  disabled?: boolean;
}

export function MenuItemRow({ item, qty, onChange, disabled = false }: Props) {
  const reason = unavailableReason(item);
  const off = disabled || reason !== null;
  return (
    <li className="flex items-start justify-between gap-3 border-b border-line py-3 last:border-b-0">
      <div className="min-w-0 space-y-0.5">
        <p className="flex items-center gap-2 font-semibold text-ink">
          <VegMarker isVeg={item.is_veg} />
          <span>{item.name}</span>
        </p>
        <p className="text-sm text-ink">
          <Money paise={item.price_paise} />
        </p>
        {item.default_variation_text ? (
          <p className="text-sm text-ink-2">Includes: {item.default_variation_text}</p>
        ) : null}
        {item.description ? <p className="text-sm text-ink-2">{item.description}</p> : null}
        {reason ? <p className="text-sm font-medium text-danger-text">{reason}</p> : null}
      </div>
      {qty === 0 ? (
        <Button
          variant="secondary"
          disabled={off}
          aria-label={`Add ${item.name}`}
          onClick={() => onChange(1)}
        >
          Add
        </Button>
      ) : (
        <div className="flex items-center" role="group" aria-label={`Quantity of ${item.name}`}>
          <Button
            variant="secondary"
            aria-label={`Remove one ${item.name}`}
            disabled={disabled}
            onClick={() => onChange(qty - 1)}
          >
            <Minus aria-hidden="true" className="size-4" />
          </Button>
          <span aria-live="polite" className="min-w-8 text-center font-bold tabular-nums">
            {qty}
            <span className="sr-only"> in your order</span>
          </span>
          <Button
            variant="secondary"
            aria-label={`Add one more ${item.name}`}
            disabled={off || qty >= MAX_QTY}
            onClick={() => onChange(qty + 1)}
          >
            <Plus aria-hidden="true" className="size-4" />
          </Button>
        </div>
      )}
    </li>
  );
}
