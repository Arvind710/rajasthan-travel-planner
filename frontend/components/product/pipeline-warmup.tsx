"use client";

import * as React from "react";
import { motion, AnimatePresence } from "motion/react";
import { Compass } from "lucide-react";
import { AgentChip, AGENT_ROSTER_ORDER, agentLabel } from "@/components/product/agent-chip";
import { usePlanStore } from "@/lib/plan-store";
import { usePrefersReducedMotion } from "@/lib/use-reduced-motion";
import { useElapsedSeconds } from "@/lib/use-elapsed-time";
import { cn } from "@/lib/utils";

// Honest rotating status lines for the gap between "Plan my trip" and the
// first clarifying question — the backend is running INTAKE (reading the
// request, extracting a profile, detecting contradictions) but publishes no
// per-step SSE frames for it, so these describe that work truthfully rather
// than faking progress. If a real `intake`/`clarify` agent_status frame
// arrives (live mode), it takes over the live region.
const WARMUP_LINES = [
  "Reading your request…",
  "Picking out dates, party and budget…",
  "Understanding your travel style…",
  "Checking for anything that needs clarifying…",
  "Warming up the planning agents…",
];

const ROTATE_MS = 2600;

export interface PipelineWarmupProps {
  className?: string;
}

/**
 * The post-landing warm-up (problem-statement §7: never a dead wait). Fills
 * the INTAKE gap before the clarify questions land with real motion — a
 * pulsing compass, a rotating honest status line, and the agent roster
 * easing in — so the wait reads as "experts spinning up", not a frozen
 * screen. Purely time/animation driven (no fake progress bar); the moment a
 * real `question` frame arrives the parent swaps this for the clarify flow.
 */
export function PipelineWarmup({ className }: PipelineWarmupProps) {
  const agentStatuses = usePlanStore((s) => s.agentStatuses);
  const reducedMotion = usePrefersReducedMotion();
  const elapsed = useElapsedSeconds(true);

  const liveMessage = agentStatuses.clarify?.message ?? agentStatuses.intake?.message ?? null;
  const [lineIndex, setLineIndex] = React.useState(0);

  React.useEffect(() => {
    if (reducedMotion) return;
    const id = window.setInterval(() => setLineIndex((i) => (i + 1) % WARMUP_LINES.length), ROTATE_MS);
    return () => window.clearInterval(id);
  }, [reducedMotion]);

  const statusLine = liveMessage ?? WARMUP_LINES[lineIndex];

  return (
    <div className={cn("mx-auto flex min-h-[60vh] w-full max-w-md flex-col items-center justify-center gap-8 px-4 py-10 text-center", className)}>
      <div className="relative flex h-24 w-24 items-center justify-center">
        {!reducedMotion && (
          <>
            <motion.span
              aria-hidden="true"
              className="absolute inset-0 rounded-full bg-surface-indigo-soft"
              animate={{ scale: [1, 1.35, 1], opacity: [0.6, 0, 0.6] }}
              transition={{ duration: 2.2, ease: "easeInOut", repeat: Infinity }}
            />
            <motion.span
              aria-hidden="true"
              className="absolute inset-2 rounded-full border-2 border-dashed border-indigo-600/40"
              animate={{ rotate: 360 }}
              transition={{ duration: 12, ease: "linear", repeat: Infinity }}
            />
          </>
        )}
        <span className="relative flex h-16 w-16 items-center justify-center rounded-full bg-indigo-700 text-fg-inverse">
          <Compass className="h-8 w-8" aria-hidden="true" />
        </span>
      </div>

      <div className="min-h-[4.5rem]">
        <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">Setting up your session</p>
        <AnimatePresence mode="wait" initial={false}>
          <motion.p
            key={statusLine}
            aria-live="polite"
            className="mt-2 text-h2 text-fg-primary"
            initial={reducedMotion ? undefined : { opacity: 0, y: 8 }}
            animate={reducedMotion ? undefined : { opacity: 1, y: 0 }}
            exit={reducedMotion ? undefined : { opacity: 0, y: -8 }}
            transition={{ duration: 0.35, ease: [0.22, 0.61, 0.36, 1] }}
          >
            {statusLine}
          </motion.p>
        </AnimatePresence>
        {elapsed >= 12 && (
          <p className="mt-1 text-small text-fg-tertiary">This usually takes a few moments — hang tight.</p>
        )}
      </div>

      <motion.ul
        aria-label="Planning agents"
        className="flex flex-wrap items-center justify-center gap-2"
        initial={reducedMotion ? undefined : "hidden"}
        animate={reducedMotion ? undefined : "shown"}
        variants={{ shown: { transition: { staggerChildren: 0.08 } } }}
      >
        {AGENT_ROSTER_ORDER.map((agent) => {
          const state = agentStatuses[agent];
          return (
            <motion.li
              key={agent}
              variants={reducedMotion ? undefined : { hidden: { opacity: 0, y: 8 }, shown: { opacity: 1, y: 0 } }}
            >
              <AgentChip agent={agent} label={agentLabel(agent)} status={state?.status ?? "idle"} city={state?.city} />
            </motion.li>
          );
        })}
      </motion.ul>
    </div>
  );
}
