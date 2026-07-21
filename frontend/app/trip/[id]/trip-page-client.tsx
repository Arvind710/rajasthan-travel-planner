"use client";

import * as React from "react";
import { Sparkles, SlidersHorizontal } from "lucide-react";
import { useTripStream } from "@/lib/use-trip-stream";
import { usePlanStore } from "@/lib/plan-store";
import { useProfileDraftStore, draftToProfileShape } from "@/lib/profile-draft-store";
import { getDataMode, loadFullJourneySseScript, loadGoldenSseScript, loadGoldenProfile } from "@/lib/fixtures";
import { revisionReplyFrames } from "@/lib/fixtures/sse-script";
import { ClarifyFlow } from "@/components/product/clarify-flow";
import { GenerationTheatre } from "@/components/product/generation-theatre";
import { PipelineWarmup } from "@/components/product/pipeline-warmup";
import { PlanDocumentView } from "@/components/product/plan-document";
import { PersonalityCard } from "@/components/product/personality-card";
import { DetailPanel } from "@/components/product/detail-panel";
import { RevisionComposer } from "@/components/product/revision-composer";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { ExportMenu } from "@/components/product/export-menu";
import { SectionFeedback } from "@/components/product/section-feedback";
import { AuthSheet } from "@/components/product/auth-sheet";
import { DeleteTripButton } from "@/components/product/delete-my-data";
import { Button } from "@/components/ui/button";
import type { TravellerProfile } from "@/lib/types/traveller";

export interface TripPageClientProps {
  tripId: string;
  /** Renders the plan read-only, with no revision composer, no detail panel, and a "shared" banner — the `/trip/[id]/share` route (phase-7 §4, route only; token wiring lands in Phase 8). */
  readOnly?: boolean;
}

/**
 * Orchestrates the whole post-landing journey (phase-7 §9): clarify →
 * generation theatre → plan document, driven purely by the plan store (no
 * client-side phase timers). Once `done` has ever been true, the document
 * view stays mounted permanently — a later revision (narrow or wide) only
 * ever updates the underlying data and triggers the diff-highlight flash;
 * it never bounces the user back to the theatre, even though a *wide*
 * revision re-enters the state machine and re-emits `agent_status` events
 * (backend/app/orchestrator/revise.py's WIDE_REENTRY_STATE) — those just
 * drive the small inline "applying your change" banner instead.
 */
export function TripPageClient({ tripId, readOnly = false }: TripPageClientProps) {
  const dataMode = getDataMode();
  // A read-only share viewer never answers clarify questions (that already
  // happened, on the owner's side) — it just wants to land on the current
  // generation result, so it gets the generation-only script (no `question`
  // frames to pause on and never get unstuck at, since nothing here ever
  // calls `advanceFixtureScript`).
  const script = React.useMemo(() => {
    if (dataMode !== "fixture") return undefined;
    return readOnly ? loadGoldenSseScript() : loadFullJourneySseScript();
  }, [dataMode, readOnly]);
  const { connection, advanceFixtureScript, playFixtureFrames } = useTripStream(tripId, { script });

  const plan = usePlanStore((s) => s.plan);
  const done = usePlanStore((s) => s.done);
  const planVersion = usePlanStore((s) => s.planVersion);
  const questionRound = usePlanStore((s) => s.questionRound);
  const sectionsReady = usePlanStore((s) => s.sectionsReady);
  const agentStatuses = usePlanStore((s) => s.agentStatuses);
  const known = useProfileDraftStore((s) => s.known);

  const profileFrozen = Boolean(agentStatuses.profile_freeze || agentStatuses.route_search || sectionsReady.length > 0 || done);

  const [personalityOpen, setPersonalityOpen] = React.useState(false);
  const [detailOpen, setDetailOpen] = React.useState(false);
  const [authOpen, setAuthOpen] = React.useState(false);
  const [revising, setRevising] = React.useState(false);
  const autoOpenedRef = React.useRef(false);
  const lastPlanVersionRef = React.useRef(planVersion);
  const revisionAnchorRef = React.useRef<HTMLDivElement>(null);

  // Share-view version pinning (EC-H-11): a read-only viewer keeps showing
  // the plan as it stood the moment this page first loaded it, even if the
  // same live SSE connection later delivers a newer revision — full token-
  // scoped snapshotting is Phase 8 scope, but a share viewer's own stream
  // connection already receives the same events an owner's tab would (live
  // mode: a real EventSource on this trip_id; fixture mode: the same
  // scripted replay), so pinning what's already arriving client-side is a
  // faithful approximation, not a fake.
  // React's documented "adjust state during render" pattern (not an effect
  // — the linted-against `set-state-in-effect` rule is specifically about
  // async/deferred effect bodies; a guarded, idempotent setState call
  // directly in the render body is the sanctioned way to cache a prop's
  // first-seen value without an extra render/flash).
  const [pinned, setPinned] = React.useState<{ plan: NonNullable<typeof plan>; version: number } | null>(null);
  // Gated on `done`, not just `plan`: the plan tree lands (via `plan_delta`)
  // one event *before* `done` sets the real `planVersion` — pinning at the
  // `plan_delta` moment would capture a stale version (still 0) and read
  // every subsequent render as "an update exists" even with no revision.
  if (readOnly && plan && done && pinned === null) {
    setPinned({ plan, version: planVersion });
  }
  const displayedPlan = readOnly ? (pinned?.plan ?? null) : plan;
  const updateExists = readOnly && pinned !== null && planVersion > pinned.version;

  // Dev/test-only bridge: lets Playwright simulate an SSE event arriving on
  // this exact connection (e.g. "the owner revised while you were viewing
  // the share link") without needing a second real backend session for
  // every E2E run. Never included in a production build.
  React.useEffect(() => {
    if (process.env.NODE_ENV === "production") return;
    (window as unknown as { __planStore?: typeof usePlanStore }).__planStore = usePlanStore;
  }, []);

  React.useEffect(() => {
    if (profileFrozen && !autoOpenedRef.current) {
      autoOpenedRef.current = true;
      setPersonalityOpen(true);
    }
  }, [profileFrozen]);

  React.useEffect(() => {
    if (planVersion !== lastPlanVersionRef.current) {
      lastPlanVersionRef.current = planVersion;
      setRevising(false);
    }
  }, [planVersion]);

  const effectiveProfile = React.useMemo(
    () => draftToProfileShape(known, dataMode === "fixture" ? (loadGoldenProfile() as unknown as Record<string, unknown>) : undefined),
    [known, dataMode],
  );

  const scrollToRevision = () => {
    revisionAnchorRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const headerActions = (
    <div className="flex flex-wrap items-center justify-end gap-1.5">
      <ExportMenu tripId={tripId} disabled={!done} />
      <Button variant="secondary" size="sm" onClick={() => setPersonalityOpen(true)}>
        <Sparkles className="h-4 w-4" aria-hidden="true" />
        Personality
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setAuthOpen(true)} disabled={!done}>
        Save this plan
      </Button>
    </div>
  );

  let body: React.ReactNode;
  if (displayedPlan) {
    body = <PlanDocumentView plan={displayedPlan} headerActions={!readOnly ? headerActions : undefined} />;
  } else if (readOnly) {
    body = (
      <div className="flex min-h-[60vh] items-center justify-center px-4">
        <p className="text-small text-fg-tertiary">This shared plan isn&apos;t ready yet.</p>
      </div>
    );
  } else if (profileFrozen) {
    body = <GenerationTheatre connection={connection} />;
  } else if (questionRound) {
    body = <ClarifyFlow tripId={tripId} onAdvanceFixture={advanceFixtureScript} />;
  } else {
    // The INTAKE gap between "Plan my trip" and the first clarifying
    // question — an animated warm-up rather than a dead "Getting started…"
    // line (problem-statement §7: the wait must never feel frozen).
    body = <PipelineWarmup />;
  }

  return (
    <main className="min-h-screen bg-surface-page">
      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-border-subtle bg-surface-page/95 px-4 py-3 backdrop-blur sm:px-6">
        <span className="text-small font-semibold text-fg-primary">Rajasthan Trip Planner</span>
        {!readOnly && (
          <Button variant="ghost" size="sm" onClick={() => setDetailOpen(true)}>
            <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
            Add more detail
          </Button>
        )}
      </div>

      {readOnly && (
        <div className="mx-auto max-w-5xl px-4 pt-4 sm:px-6">
          <AdvisoryBanner tone="neutral" icon="info" title="Shared, read-only view">
            You&apos;re viewing a shared trip plan. The owner may have made changes since this link was shared.
          </AdvisoryBanner>
          {updateExists && (
            <AdvisoryBanner tone="marigold" icon="info" title="An update exists" className="mt-3">
              The owner has revised this trip since this link was shared. You&apos;re still viewing the version from when it was
              shared — reload the page to see the latest.
            </AdvisoryBanner>
          )}
        </div>
      )}

      {body}

      {!readOnly && done && plan && revising && (
        <div className="mx-auto max-w-5xl px-4 sm:px-6">
          <AdvisoryBanner tone="neutral" icon="info" title="Applying your change…">
            Updating just the part of your plan that&apos;s affected.
          </AdvisoryBanner>
        </div>
      )}

      {!readOnly && done && plan && (
        <div className="mx-auto max-w-5xl px-4 pb-2 sm:px-6">
          <SectionFeedback tripId={tripId} section="overall_plan" />
        </div>
      )}

      {!readOnly && done && plan && (
        <div ref={revisionAnchorRef}>
          <RevisionComposer
            tripId={tripId}
            onFixtureRevision={() => playFixtureFrames(revisionReplyFrames(usePlanStore.getState().lastEventId + 1))}
            onSubmitted={() => setRevising(true)}
          />
        </div>
      )}

      {!readOnly && done && plan && (
        <div className="mx-auto max-w-5xl px-4 py-8 text-center sm:px-6">
          <DeleteTripButton
            tripId={tripId}
            className="text-caption text-fg-tertiary underline underline-offset-4 hover:text-status-dead"
          />
        </div>
      )}

      {!readOnly && (
        <>
          <PersonalityCard profile={effectiveProfile as unknown as TravellerProfile} open={personalityOpen} onOpenChange={setPersonalityOpen} />
          <DetailPanel
            tripId={tripId}
            open={detailOpen}
            onOpenChange={setDetailOpen}
            frozen={profileFrozen}
            onRouteToRevision={scrollToRevision}
            profile={effectiveProfile}
          />
          <AuthSheet open={authOpen} onOpenChange={setAuthOpen} />
        </>
      )}
    </main>
  );
}
