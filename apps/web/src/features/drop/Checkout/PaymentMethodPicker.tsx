import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import type { PaymentMethod } from "@/lib/api";
import { usePaymentOptions } from "../api";

interface Props {
  code: string;
  enabled: boolean;
  value: PaymentMethod | null;
  onChange: (m: PaymentMethod) => void;
}

export const NO_PAYMENT_COPY = "No payment method available right now.";

/** Methods come from Swiggy's payment options. We never ask for a UPI ID. */
export function PaymentMethodPicker({ code, enabled, value, onChange }: Props) {
  const opts = usePaymentOptions(code, enabled);
  if (opts.isPending)
    return (
      <LoadingRegion label="Loading payment methods">
        <Skeleton className="h-12 w-full" />
      </LoadingRegion>
    );
  if (opts.isError) return <ErrorState error={opts.error} onRetry={() => void opts.refetch()} />;
  const { cod, upi } = opts.data;
  if (!cod && !upi)
    return (
      <div className="space-y-2" role="status">
        <p className="font-medium text-ink">{NO_PAYMENT_COPY}</p>
        <Button variant="secondary" disabled={opts.isFetching} onClick={() => void opts.refetch()}>
          Check again
        </Button>
      </div>
    );
  const rows: { m: PaymentMethod; title: string; body: string }[] = [];
  if (cod)
    rows.push({ m: "COD", title: "Cash on delivery", body: "Pay the rider or marshal in cash." });
  if (upi)
    rows.push({
      m: "UPI",
      title: "UPI",
      body: "You pay on a Swiggy page. The order is not placed until Swiggy confirms the payment.",
    });
  return (
    <fieldset className="space-y-2">
      <legend className="sr-only">Payment method</legend>
      <RadioGroup
        value={value ?? ""}
        onValueChange={(v) => onChange(v as PaymentMethod)}
        aria-label="Payment method"
      >
        {rows.map((r) => (
          <label
            key={r.m}
            htmlFor={`pm-${r.m}`}
            className="flex min-h-11 cursor-pointer items-start gap-3 border border-line bg-card p-3 has-[[data-state=checked]]:border-ink"
          >
            <RadioGroupItem id={`pm-${r.m}`} value={r.m} className="mt-0.5" />
            <span>
              <span className="block font-semibold text-ink">{r.title}</span>
              <span className="block text-sm text-ink-2">{r.body}</span>
            </span>
          </label>
        ))}
      </RadioGroup>
    </fieldset>
  );
}
