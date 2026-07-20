"use client";

import * as React from "react";
import { usePlanStore } from "@/lib/plan-store";

const FLASH_MS = 3000;

function parsePaths(paths: string[]): { flashingDays: Set<number>; flashingSections: Set<string> } {
  const days = new Set<number>();
  const sections = new Set<string>();
  for (const path of paths) {
    const segments = path.split("/").filter(Boolean);
    if (segments[0] === "days" && segments[1] !== undefined) {
      const idx = Number(segments[1]);
      if (Number.isFinite(idx)) days.add(idx + 1);
    } else if (segments[0]) {
      sections.add(segments[0]);
    } else {
      sections.add("at_a_glance");
    }
  }
  return { flashingDays: days, flashingSections: sections };
}

/** Which days/sections a just-applied revision touched, for a brief marigold flash (phase-7 §4.4 "diff made visible", §4.7). Clears itself after FLASH_MS. */
export function useDiffHighlight(): { flashingDays: Set<number>; flashingSections: Set<string> } {
  const lastRevisionPatchPaths = usePlanStore((s) => s.lastRevisionPatchPaths);
  // Remembers which *specific* patch-paths array has already been cleared —
  // compared by reference, so a brand new revision (a new array instance
  // from the store) is "active" again even if its contents happen to
  // coincide with a previous one. The timer's setState call lives inside
  // the setTimeout callback, not synchronously in the effect body.
  const [clearedRef, setClearedRef] = React.useState<string[] | null>(null);

  React.useEffect(() => {
    if (lastRevisionPatchPaths.length === 0) return;
    const timer = window.setTimeout(() => setClearedRef(lastRevisionPatchPaths), FLASH_MS);
    return () => window.clearTimeout(timer);
  }, [lastRevisionPatchPaths]);

  return React.useMemo(
    () => parsePaths(clearedRef === lastRevisionPatchPaths ? [] : lastRevisionPatchPaths),
    [clearedRef, lastRevisionPatchPaths],
  );
}
