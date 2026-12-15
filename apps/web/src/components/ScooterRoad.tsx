import { motion, useReducedMotion } from "framer-motion";

/** Decorative scooter on a road. Static when the user prefers reduced motion. */
export function ScooterRoad() {
  const reduce = useReducedMotion();
  return (
    <div
      aria-hidden="true"
      data-testid="scooter-road"
      className="relative h-16 overflow-hidden rounded-card bg-ink/90"
    >
      <div className="absolute inset-x-0 top-1/2 border-t-2 border-dashed border-white/50" />
      <motion.svg
        data-reduced-motion={reduce ? "true" : "false"}
        viewBox="0 0 64 40"
        className="absolute bottom-3 size-10"
        initial={{ left: reduce ? "45%" : "-12%" }}
        animate={{ left: reduce ? "45%" : "104%" }}
        transition={reduce ? { duration: 0 } : { duration: 6, ease: "linear", repeat: Infinity }}
      >
        <circle cx="12" cy="30" r="6" fill="#fff" />
        <circle cx="52" cy="30" r="6" fill="#fff" />
        <path
          d="M12 30h22l6-16h8"
          fill="none"
          stroke="#FC8019"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <rect x="26" y="6" width="14" height="12" rx="3" fill="#FC8019" />
      </motion.svg>
    </div>
  );
}
