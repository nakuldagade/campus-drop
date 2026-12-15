import { cn } from "@/lib/utils";

/** Our own wordmark in Plus Jakarta Sans. No Swiggy styling, no Swiggy logo. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex flex-col leading-none", className)}>
      <span className="text-xl font-extrabold tracking-tight text-ink">
        Campus Drop
        <span aria-hidden="true" className="text-brand">
          .
        </span>
      </span>
      <span className="mt-0.5 text-[11px] font-semibold uppercase tracking-widest text-ink-2">
        by INNOVENTORS
      </span>
    </span>
  );
}
