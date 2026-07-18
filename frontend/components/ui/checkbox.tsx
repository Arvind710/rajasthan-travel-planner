"use client";

import * as React from "react";
import * as CheckboxPrimitive from "@radix-ui/react-checkbox";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

const Checkbox = React.forwardRef<
  React.ElementRef<typeof CheckboxPrimitive.Root>,
  React.ComponentPropsWithoutRef<typeof CheckboxPrimitive.Root>
>(({ className, ...props }, ref) => (
  // The Root is the real tap target — 44px (EC-H-05) — kept visually
  // invisible; a smaller inner square carries the actual checkbox look, so
  // dense lists don't feel oversized while the hit area still clears the bar.
  <CheckboxPrimitive.Root
    ref={ref}
    className={cn(
      "peer inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-[4px]",
      "focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50",
      // Root (not a sibling) carries data-state, so the checked look on the
      // inner visual square is set via a descendant selector, not peer-*.
      "[&[data-state=checked]_span]:border-indigo-700 [&[data-state=checked]_span]:bg-indigo-700",
      className,
    )}
    {...props}
  >
    <span
      aria-hidden="true"
      className="flex h-5 w-5 items-center justify-center rounded-[4px] border border-border-default bg-surface-raised transition-colors"
    >
      <CheckboxPrimitive.Indicator className="flex text-fg-inverse">
        <Check className="h-3.5 w-3.5" aria-hidden="true" />
      </CheckboxPrimitive.Indicator>
    </span>
  </CheckboxPrimitive.Root>
));
Checkbox.displayName = "Checkbox";

export { Checkbox };
