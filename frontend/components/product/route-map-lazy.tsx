"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { SectionSkeleton } from "@/components/product/section-skeleton";
import { useInViewport } from "@/lib/use-in-viewport";
import type { RouteMapProps } from "@/components/product/route-map";

/**
 * MapLibre GL is a heavy dependency (§4.5 "Bundle hygiene: MapLibre ...
 * dynamically imported") — code-split via next/dynamic (`ssr: false` since
 * MapLibre touches `window`/canvas at construction time) AND mount-gated on
 * viewport visibility below. Code-splitting alone only defers *downloading*
 * the module; actually constructing a MapLibre GL map is real, measurable
 * CPU work (confirmed via Lighthouse's bootup-time audit: ~3s of scripting
 * per instance under mobile CPU throttling) that still blocks the main
 * thread the instant the component mounts, wherever it sits on the page.
 * Gating the mount on viewport visibility keeps that cost off a long page's
 * initial-load timeline entirely until the user actually scrolls there —
 * this is the entry point every screen should import instead of
 * route-map.tsx directly.
 */
const RouteMapImpl = dynamic(() => import("@/components/product/route-map").then((m) => m.RouteMap), {
  ssr: false,
  loading: () => <SectionSkeleton variant="stay-card" className="aspect-video w-full" />,
});

export function RouteMapLazy(props: RouteMapProps) {
  const { ref, inView } = useInViewport<HTMLDivElement>("400px");

  return (
    <div ref={ref}>
      {inView ? <RouteMapImpl {...props} /> : <SectionSkeleton variant="stay-card" className="aspect-video w-full" />}
    </div>
  );
}
