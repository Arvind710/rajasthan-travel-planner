"use client";

import * as React from "react";
import Image from "next/image";
import { cn } from "@/lib/utils";

/**
 * A scalloped jharokha-arch silhouette (Rajasthani window motif), expressed
 * as an objectBoundingBox clip-path so it scales to any container aspect
 * ratio. One shared definition, per phase-6 §4.1 ("one reusable SVG
 * clip-path/mask component").
 */
const ARCH_CLIP_PATH_D =
  "M0,1 L0,0.385 C0,0.385 0.05,0.292 0.12,0.262 C0.18,0.231 0.2,0.154 0.25,0.108 C0.3,0.062 0.4,0.015 0.5,0.015 C0.6,0.015 0.7,0.062 0.75,0.108 C0.8,0.154 0.82,0.231 0.88,0.262 C0.95,0.292 1,0.385 1,0.385 L1,1 Z";

export interface ArchFrameProps {
  src: string;
  alt: string;
  className?: string;
  priority?: boolean;
  sizes?: string;
  /** Render a plain rounded-rect fallback instead of the arch (e.g. dense grid thumbnails). */
  variant?: "arch" | "rounded";
}

export function ArchFrame({
  src,
  alt,
  className,
  priority,
  sizes = "(max-width: 768px) 100vw, 33vw",
  variant = "arch",
}: ArchFrameProps) {
  const reactId = React.useId();
  const clipId = `arch-${reactId.replace(/[^a-zA-Z0-9]/g, "")}`;

  if (variant === "rounded") {
    return (
      <div className={cn("relative overflow-hidden rounded-[var(--radius-card)]", className)}>
        <Image src={src} alt={alt} fill sizes={sizes} priority={priority} className="object-cover" />
      </div>
    );
  }

  return (
    <div
      className={cn("relative overflow-hidden bg-surface-sunken", className)}
      style={{ clipPath: `url(#${clipId})` }}
    >
      <svg width="0" height="0" className="absolute" aria-hidden="true" focusable="false">
        <defs>
          <clipPath id={clipId} clipPathUnits="objectBoundingBox">
            <path d={ARCH_CLIP_PATH_D} />
          </clipPath>
        </defs>
      </svg>
      <Image src={src} alt={alt} fill sizes={sizes} priority={priority} className="object-cover" />
    </div>
  );
}
