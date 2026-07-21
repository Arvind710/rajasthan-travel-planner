"use client";

import * as React from "react";
import { motion, AnimatePresence } from "motion/react";
import { CheckCircle2 } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { agentLabel } from "@/components/product/agent-chip";
import { AgentRosterRail } from "@/components/product/agent-roster-rail";
import { usePlanStore } from "@/lib/plan-store";
import { usePrefersReducedMotion } from "@/lib/use-reduced-motion";
import { useElapsedSeconds } from "@/lib/use-elapsed-time";
import type { StreamConnectionState } from "@/lib/use-trip-stream";
import { cn } from "@/lib/utils";

const SECTION_ORDER = ["local_intel", "itinerary", "stays", "transport", "food", "experiences"] as const;
const SECTION_TITLES: Record<(typeof SECTION_ORDER)[number], string> = {
  local_intel: "Local intel",
  itinerary: "Day-by-day itinerary",
  stays: "Stays",
  transport: "Transport & logistics",
  food: "Food & dining",
  experiences: "Signature experiences",
};

const FINISHING_STAGES = ["budget_reconcile", "critic", "verify"] as const;

function reassuranceCopy(elapsed: number, sectionsReadyCount: number): string {
  // A real live run is minutes, not seconds (critic loops + provider
  // latency), so the copy keeps acknowledging progress well past 45s rather
  // than freezing on one line — the wait should always read as "still
  // actively working", never "stuck".
  if (elapsed < 15) return "Getting started — reading your profile and scouting the circuit…";
  if (elapsed < 60) return `Agents are working through your trip (${sectionsReadyCount}/6 sections ready)…`;
  if (elapsed < 120) return `Building the details — stays, transport, food and experiences (${sectionsReadyCount}/6 ready)…`;
  if (elapsed < 210) return "Reconciling the budget and running the taste critic over your plan…";
  return "Almost there — verifying every live link and double-checking prices before we hand it over…";
}

export interface GenerationTheatreProps {
  connection: StreamConnectionState;
  className?: string;
}

/**
 * The generation theatre (phase-7 §4.3) — the make-or-break 60–90s wait.
 * Purely event-driven off the plan store (never a client-side timer
 * pretending to be progress, per §7's guardrail): skeleton section cards
 * flip to a "ready" summary the moment their `section_ready` event lands,
 * the agent roster rail lights up per `agent_status`, and reassurance copy
 * is keyed off real elapsed time + real section count, not a fake script.
 *
 * The real backend (SectionBuildHandler) only sends a short summary string
 * per section, not the section's actual content — full plan data arrives in
 * one patch at COMPOSE. This theatre is honest about that: it shows
 * "ready" summaries, not fabricated partial content, and the route map only
 * mounts once the real city sequence exists (post-COMPOSE, in the plan
 * document view) rather than faking progressive arcs.
 */
export function GenerationTheatre({ connection, className }: GenerationTheatreProps) {
  const sectionsReady = usePlanStore((s) => s.sectionsReady);
  const agentStatuses = usePlanStore((s) => s.agentStatuses);
  const errors = usePlanStore((s) => s.errors);
  const notices = usePlanStore((s) => s.notices);
  const reducedMotion = usePrefersReducedMotion();
  const elapsed = useElapsedSeconds(true);

  const degradationNotices = notices.filter((n) => n.code !== "SEASONAL_WARNING" && n.code !== "VERIFY_STALE");

  const fillMotion = reducedMotion
    ? {}
    : {
        initial: { opacity: 0, y: 16 },
        animate: { opacity: 1, y: 0 },
        transition: { duration: 0.3, ease: [0.22, 0.61, 0.36, 1] as const },
      };

  return (
    <div className={cn("mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-8 sm:px-6 lg:flex-row lg:items-start lg:gap-10", className)}>
      <div className="min-w-0 flex-1">
        <div className="mb-6">
          <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">Building your plan</p>
          <h1 className="mt-1 text-h1 text-fg-primary">Watching experts work</h1>
          <p aria-live="polite" className="mt-1 text-small text-fg-secondary">
            {reassuranceCopy(elapsed, sectionsReady.length)}
          </p>
        </div>

        {connection === "reconnecting" && (
          <AdvisoryBanner tone="neutral" icon="reconnect" title="Reconnecting…" className="mb-4">
            Your connection dropped — we&apos;re retrying automatically and nothing you&apos;ve done is lost.
          </AdvisoryBanner>
        )}

        {errors.map((err, i) => (
          <AdvisoryBanner key={`${err.code}-${i}`} tone={err.recoverable ? "neutral" : "danger"} icon="warning" title="A step needed a workaround" className="mb-4">
            {err.message}
          </AdvisoryBanner>
        ))}

        {degradationNotices.map((notice, i) => (
          <AdvisoryBanner key={`${notice.code}-${i}`} tone="neutral" icon="info" title="Plan continuing, with a note" className="mb-4">
            {notice.message}
          </AdvisoryBanner>
        ))}

        <div className="flex flex-col gap-5">
          {SECTION_ORDER.map((domain) => {
            const ready = sectionsReady.includes(domain);
            const status = agentStatuses[domain];
            return (
              <div key={domain}>
                <AnimatePresence mode="wait" initial={false}>
                  {ready ? (
                    <motion.div key="ready" {...fillMotion} className="rounded-[var(--radius-hero)] border border-status-verified/30 bg-status-verified/5 p-5">
                      <div className="flex items-center gap-2 text-small font-semibold text-status-verified">
                        <CheckCircle2 className="h-4 w-4 flex-none" aria-hidden="true" />
                        {SECTION_TITLES[domain]}
                      </div>
                      <p className="mt-1 text-small text-fg-secondary">{String(status?.message ?? "Ready.")}</p>
                    </motion.div>
                  ) : (
                    // Mirrors the ready card's own box shape (border, padding,
                    // icon+title row, one message line) rather than a
                    // richer per-section mockup (day-card/stay-card): the
                    // theatre only ever shows a short summary once ready
                    // (real content arrives later, at COMPOSE — see this
                    // component's own doc comment), so a fancier skeleton
                    // would both misrepresent what's coming and — the
                    // reason this was changed — collapse to a much shorter
                    // box on "ready", shifting every section below it
                    // (measured CLS ~0.107, over the <0.1 budget). Matching
                    // heights keeps the swap's layout shift near zero.
                    <motion.div
                      key="skeleton"
                      {...fillMotion}
                      className="rounded-[var(--radius-hero)] border border-border-subtle bg-surface-raised p-5"
                    >
                      <p
                        aria-live="polite"
                        className={cn("mb-2 min-h-[1.4em] text-caption text-fg-tertiary", !status && "invisible")}
                      >
                        {status ? `${agentLabel(domain)}${status.city ? ` · ${status.city}` : ""} — ${status.message}` : " "}
                      </p>
                      <div className="flex items-center gap-2">
                        <Skeleton className="h-4 w-4 flex-none rounded-full" />
                        <Skeleton className="h-4 w-40 max-w-[70%]" />
                      </div>
                      <Skeleton className="mt-1 h-[1.05rem] w-2/3" />
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            );
          })}

          <ul className="flex flex-col gap-1.5 border-t border-border-subtle pt-4 text-small text-fg-secondary">
            {FINISHING_STAGES.map((stage) => {
              const status = agentStatuses[stage];
              return (
                <li key={stage} className="flex items-center gap-2">
                  {status ? (
                    <CheckCircle2 className="h-3.5 w-3.5 flex-none text-status-verified" aria-hidden="true" />
                  ) : (
                    <span className="h-3.5 w-3.5 flex-none rounded-full border border-border-default" aria-hidden="true" />
                  )}
                  <span className={status ? "text-fg-primary" : "text-fg-tertiary"}>
                    {agentLabel(stage)}
                    {status ? `: ${status.message}` : ""}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      </div>

      <AgentRosterRail />
    </div>
  );
}
