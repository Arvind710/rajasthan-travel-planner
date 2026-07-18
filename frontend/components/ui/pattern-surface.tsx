"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface PatternSurfaceProps {
  className?: string;
  /** 0.03–0.05 per phase-6 §4.1 ("block-print pattern at 3-5% opacity"). */
  opacity?: number;
  color?: string;
}

/**
 * Inline SVG block-print-inspired motif (diamond rosette lattice), tiled at
 * very low opacity as a decorative background layer. Purely decorative —
 * always aria-hidden, never carries content.
 */
export function PatternSurface({ className, opacity = 0.04, color = "var(--color-maroon-700)" }: PatternSurfaceProps) {
  const reactId = React.useId();
  const patternId = `pattern-${reactId.replace(/[^a-zA-Z0-9]/g, "")}`;

  return (
    <svg
      aria-hidden="true"
      focusable="false"
      className={cn("pointer-events-none absolute inset-0 h-full w-full", className)}
      style={{ opacity, color }}
    >
      <defs>
        <pattern id={patternId} width="28" height="28" patternUnits="userSpaceOnUse" patternTransform="rotate(15)">
          <path d="M14 2 L24 14 L14 26 L4 14 Z" fill="none" stroke="currentColor" strokeWidth="1" />
          <circle cx="14" cy="14" r="1.6" fill="currentColor" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#${patternId})`} />
    </svg>
  );
}
