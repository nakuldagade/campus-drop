import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** shadcn/ui Button, styled square to follow the Builders Club look. */
export const buttonVariants = cva(
  "inline-flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-none px-5 text-base font-bold transition-colors disabled:pointer-events-none disabled:opacity-60",
  {
    variants: {
      variant: {
        primary: "bg-brand text-on-brand hover:bg-brand-600 active:bg-brand-600",
        secondary: "border-[0.8px] border-ink/35 bg-transparent text-ink hover:bg-ink/5",
        ghost: "text-ink hover:bg-ink/5",
        danger: "bg-danger-text text-white hover:bg-danger-text/90",
      },
      block: { true: "w-full", false: "" },
    },
    defaultVariants: { variant: "primary", block: false },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

export function Button({
  className,
  variant,
  block,
  asChild = false,
  type = "button",
  ...props
}: ButtonProps) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      {...(asChild ? {} : { type })}
      className={cn(buttonVariants({ variant, block }), className)}
      {...props}
    />
  );
}

/** Class helper for router links that look like buttons. */
export const linkButtonClass = (
  variant: "primary" | "secondary" | "ghost" = "primary",
  block = false,
) => buttonVariants({ variant, block });
