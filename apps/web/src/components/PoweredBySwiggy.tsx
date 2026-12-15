import logoUrl from "@/assets/brand/swiggy-square.svg";
import { cn } from "@/lib/utils";

interface PoweredBySwiggyProps {
  /** 24 px logo and 14 px text (the brand minimums). Default is 32 px / 16 px. */
  compact?: boolean;
  className?: string;
}

/**
 * Required near results, cart, confirmation and tracking.
 * The logo is the official asset, unmodified (no recolour, no distortion, no filter).
 * It is decorative (alt=""); the text is the accessible label.
 * 8 px padding on the white surface gives the required clear space; gap is 8 px.
 */
export function PoweredBySwiggy({ compact = false, className }: PoweredBySwiggyProps) {
  const size = compact ? 24 : 32;
  return (
    <span
      data-testid="powered-by-swiggy"
      className={cn(
        "inline-flex items-center gap-2 rounded-input bg-white p-2 font-semibold text-ink ring-1 ring-line",
        compact ? "text-sm" : "text-base",
        className,
      )}
    >
      <img src={logoUrl} alt="" width={size} height={size} style={{ width: size, height: size }} />
      <span>Powered by Swiggy</span>
    </span>
  );
}
