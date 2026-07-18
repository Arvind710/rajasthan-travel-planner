import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-caption font-medium whitespace-nowrap",
  {
    variants: {
      variant: {
        neutral: "border-border-default bg-surface-sunken text-fg-secondary",
        indigo: "border-transparent bg-surface-indigo-soft text-indigo-700",
        marigold: "border-transparent bg-marigold-500 text-fg-on-marigold",
        verified: "border-transparent bg-status-verified/15 text-status-verified",
        flag: "border-transparent bg-status-flag/15 text-status-flag",
        dead: "border-transparent bg-status-dead/15 text-status-dead",
      },
    },
    defaultVariants: { variant: "neutral" },
  },
);

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
