"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { useInViewport } from "@/lib/use-in-viewport";

export function GallerySection({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className="scroll-mt-20 border-b border-border-subtle py-10 first:pt-0 last:border-b-0">
      <h2 className="text-h1 text-fg-primary">{title}</h2>
      {description && <p className="mt-1 max-w-2xl text-small text-fg-secondary">{description}</p>}
      <div className="mt-6 flex flex-col gap-8">{children}</div>
    </section>
  );
}

export function StateBlock({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <p className="text-caption font-semibold uppercase tracking-wide text-fg-tertiary">{label}</p>
      <div>{children}</div>
    </div>
  );
}

/** Wraps children in a fixed 390px-wide frame so the mobile state is visibly distinct on desktop too. */
export function MobileFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="w-[390px] max-w-full overflow-hidden rounded-[var(--radius-card)] border border-border-default bg-surface-page p-4">
      {children}
    </div>
  );
}

/**
 * Defers mounting `children` until the wrapper scrolls near the viewport.
 * A page-element (`<XyzGallery />`) passed as `children` is just a cheap
 * descriptor until React actually reconciles it — gating that reconciliation
 * behind IntersectionObserver keeps ~25 sections' worth of components (each
 * with several Radix primitives) from all hydrating on initial load. This is
 * the same pattern RouteMapLazy uses for MapLibre specifically, generalized:
 * any real product page with many long-scroll sections (e.g. a full day-by-
 * day itinerary) should reach for this too, not just this gallery.
 */
export function LazyMount({
  children,
  id,
  minHeight = 200,
}: {
  children: React.ReactNode;
  /** Stamped on the wrapper so `#id` deep links (the gallery nav, a shared
   * URL) can find *something* to scroll to before the real content — with
   * no id, a hash pointing at a not-yet-mounted section has nothing to
   * anchor to and the browser's native scroll-to-anchor silently no-ops. */
  id?: string;
  minHeight?: number;
}) {
  const { ref, inView } = useInViewport<HTMLDivElement>("600px");

  return (
    <div ref={ref} id={inView ? undefined : id}>
      {inView ? children : <div style={{ minHeight }} aria-hidden="true" />}
    </div>
  );
}
