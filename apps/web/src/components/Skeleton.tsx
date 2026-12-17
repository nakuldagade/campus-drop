import { cn } from "@/lib/utils";

/** A pulsing placeholder block. Decorative: wrap groups in <LoadingRegion>. */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("animate-pulse rounded-input bg-ink/10 motion-reduce:animate-none", className)}
    />
  );
}

/** Announces a loading state once to assistive tech and fixes layout via its children. */
export function LoadingRegion({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div role="status" aria-busy="true" aria-label={label}>
      {children}
    </div>
  );
}
