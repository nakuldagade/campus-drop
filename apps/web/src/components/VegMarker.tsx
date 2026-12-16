import { cn } from "@/lib/utils";

/** Square veg / non-veg marker. `null` (unknown) renders nothing rather than guessing. */
export function VegMarker({ isVeg, className }: { isVeg: boolean | null; className?: string }) {
  if (isVeg === null) return null;
  return (
    <span
      role="img"
      aria-label={isVeg ? "Vegetarian" : "Non-vegetarian"}
      className={cn(
        "inline-flex size-4 shrink-0 items-center justify-center border-2 bg-white",
        isVeg ? "border-success-text" : "border-danger-text",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn("size-2 rounded-pill", isVeg ? "bg-success-text" : "bg-danger-text")}
      />
    </span>
  );
}
