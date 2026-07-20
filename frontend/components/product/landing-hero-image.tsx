"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface LandingHeroImageProps {
  className?: string;
  imgClassName?: string;
  /** Crops the same self-hosted artwork to a different focal region — used for the ArchFrame-masked focal element vs. the full-bleed background. */
  objectPosition?: string;
}

/**
 * Self-hosted, color-graded-to-palette Rajasthan skyline artwork
 * (`public/landing-hero.svg` — an original layered illustration, not a
 * licensed photograph; see PROGRESS.md's Phase 7 entry for why). Loads with
 * a graceful blur-up: a CSS gradient placeholder (matching the artwork's
 * own sunset gradient) shows immediately, and the real asset cross-fades in
 * on load. Deliberately a plain `<img>`, not `next/image` — the asset is an
 * SVG, which the Next.js image optimizer only serves unoptimized/with extra
 * CSP config, and an inline vector has no real "large download" problem
 * `next/image` solves anyway (per-route Lighthouse budget already covers
 * the load-weight concern, checked in `check:lighthouse`).
 */
export function LandingHeroImage({ className, imgClassName, objectPosition = "center" }: LandingHeroImageProps) {
  const [loaded, setLoaded] = React.useState(false);

  return (
    <div className={cn("relative overflow-hidden bg-[linear-gradient(180deg,#fbf8f1_0%,#f6dfb8_42%,#e8a13d_68%,#7a2e2e_100%)]", className)}>
      {/* eslint-disable-next-line @next/next/no-img-element -- self-hosted SVG artwork, see comment above */}
      <img
        src="/landing-hero.svg"
        alt=""
        aria-hidden="true"
        onLoad={() => setLoaded(true)}
        style={{ objectPosition }}
        className={cn(
          "h-full w-full object-cover transition-opacity duration-[var(--duration-slow)] ease-[var(--ease-out-soft)] motion-reduce:transition-none",
          loaded ? "opacity-100" : "opacity-0",
          imgClassName,
        )}
      />
    </div>
  );
}
