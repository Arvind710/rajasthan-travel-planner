import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  // font-sans is explicit (not inherited) so buttons never pick up the
  // display serif from an ancestor heading context — Fraunces is for
  // headings only, per architecture.md §5.2's type-contrast rule.
  "inline-flex items-center justify-center gap-2 overflow-hidden whitespace-nowrap text-ellipsis rounded-[var(--radius-control)] font-sans font-medium transition-colors duration-150 ease-[var(--ease-out-soft)] disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "bg-indigo-700 text-fg-inverse hover:bg-indigo-600 shadow-[var(--shadow-soft-1)]",
        secondary:
          "bg-surface-raised text-fg-primary border border-border-default hover:bg-surface-sunken",
        accent: "bg-marigold-500 text-fg-on-marigold hover:bg-marigold-600",
        ghost: "text-fg-primary hover:bg-surface-sunken",
        destructive: "bg-danger text-fg-inverse hover:opacity-90",
        // Text sizing stays link-like (no visible padding/fill); the
        // 44px-tall tap target still applies (EC-H-05) via the
        // compoundVariants below — an invisible-but-real hit area, not a
        // visual size bump.
        link: "text-fg-link underline-offset-4 hover:underline",
      },
      // Every size clears the 44px touch-target floor (EC-H-05/EV-P6-03);
      // "sm" varies font-size/horizontal padding only, never height.
      size: {
        sm: "h-11 px-3 text-caption",
        md: "h-11 px-4 text-small",
        lg: "h-12 px-6 text-[1.0625rem]",
      },
    },
    compoundVariants: [
      { variant: "link", size: "sm", className: "h-11 p-0" },
      { variant: "link", size: "md", className: "h-11 p-0" },
      { variant: "link", size: "lg", className: "h-11 p-0" },
    ],
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return <Comp className={cn(buttonVariants({ variant, size }), className)} ref={ref} {...props} />;
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
