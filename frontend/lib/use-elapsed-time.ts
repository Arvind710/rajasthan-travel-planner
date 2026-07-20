"use client";

import * as React from "react";

/** Seconds elapsed since mount, ticking every second — drives the generation theatre's elapsed-time-aware reassurance copy (phase-7 §4.3: ">45s: verifying live links..."). */
export function useElapsedSeconds(active: boolean): number {
  const [elapsed, setElapsed] = React.useState(0);

  React.useEffect(() => {
    if (!active) return;
    const start = Date.now();
    // The setState calls all live inside the interval callback (async), not
    // synchronously in the effect body — the first tick (at ~1s) reports
    // elapsed=0/1, which is an imperceptible difference from a synchronous
    // reset for a "watching experts work" reassurance copy, not a precise
    // stopwatch.
    const interval = window.setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(interval);
  }, [active]);

  return elapsed;
}
