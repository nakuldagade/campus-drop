import { motion, useReducedMotion } from "framer-motion";

interface ScooterRoadProps {
  /**
   * 0..1 progress towards the gate. When given, the scooter sits at that point (a countdown);
   * otherwise it loops along the road as decoration.
   */
  progress?: number;
}

/** Decorative scooter on a road. Static when the user prefers reduced motion. */
export function ScooterRoad({ progress }: ScooterRoadProps) {
  const reduce = useReducedMotion();
  const counting = progress !== undefined;
  const at = counting ? `${Math.round(Math.min(1, Math.max(0, progress)) * 88)}%` : "45%";
  return (
    <div
      aria-hidden="true"
      data-testid="scooter-road"
      className="relative h-20 overflow-hidden rounded-card border-b-4 border-brand bg-dark"
    >
      {/* kerb line, lane dashes and a "gate" post so the road never reads as an empty bar */}
      <div className="absolute inset-x-0 top-3 border-t-2 border-white/30" />
      <div className="absolute inset-x-0 top-[55%] border-t-2 border-dashed border-white/60" />
      <div className="absolute inset-y-0 right-[8%] w-1 bg-brand/80" />
      <motion.svg
        data-reduced-motion={reduce ? "true" : "false"}
        data-progress={counting ? at : undefined}
        viewBox="0 0 64 40"
        className="absolute bottom-2 h-14 w-20"
        initial={{ left: counting || reduce ? at : "0%" }}
        animate={{ left: counting || reduce ? at : "88%" }}
        transition={
          reduce
            ? { duration: 0 }
            : counting
              ? { duration: 1, ease: "linear" }
              : { duration: 6, ease: "linear", repeat: Infinity, repeatType: "loop" }
        }
      >
        <circle cx="12" cy="30" r="6" fill="#fff" />
        <circle cx="52" cy="30" r="6" fill="#fff" />
        <path
          d="M12 30h22l6-16h8"
          fill="none"
          stroke="var(--brand)"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <rect x="26" y="6" width="14" height="12" rx="3" fill="var(--brand)" />
      </motion.svg>
    </div>
  );
}
