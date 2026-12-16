import { formatPaise } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Renders a server-provided integer-paise amount with Indian grouping. It never computes:
 * pass the value the API returned. Negative values (discounts) render with a leading minus.
 */
export function Money({ paise, className }: { paise: number; className?: string }) {
  return (
    <span data-money={paise} className={cn("tabular-nums", className)}>
      {formatPaise(paise)}
    </span>
  );
}
