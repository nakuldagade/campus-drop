import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-input px-4 text-base font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60",
  {
    variants: {
      variant: {
        primary: "bg-brand text-on-brand hover:bg-brand-600 active:bg-brand-600",
        secondary: "border border-ink-2/40 bg-card text-ink hover:bg-bg",
        ghost: "text-ink hover:bg-ink/5",
        danger: "bg-danger-text text-white hover:bg-danger-text/90",
      },
      block: { true: "w-full", false: "" },
    },
    defaultVariants: { variant: "primary", block: false },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof button> {}

export function Button({ className, variant, block, type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn(button({ variant, block }), className)} {...props} />;
}

/** Shared look for anchors that act as buttons. */
export const linkButtonClass = (
  variant: "primary" | "secondary" | "ghost" = "primary",
  block = false,
) => button({ variant, block });
