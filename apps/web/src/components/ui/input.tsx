import { forwardRef, type InputHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** shadcn/ui Input. */
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, type, ...props }, ref) {
    return (
      <input
        ref={ref}
        type={type}
        className={cn(
          "min-h-11 w-full rounded-input border border-ink/50 bg-card px-3 text-base text-ink placeholder:text-ink-2",
          className,
        )}
        {...props}
      />
    );
  },
);
