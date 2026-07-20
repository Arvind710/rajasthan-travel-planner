"use client";

import Link from "next/link";
import { Sparkles } from "lucide-react";
import type { PlanDocument } from "@/lib/types/plan";
import { PlanDocumentView } from "@/components/product/plan-document";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { Button } from "@/components/ui/button";

/**
 * Phase 8 §4.2: the real, token-scoped read-only share view — distinct
 * from Phase 7's `/trip/[id]/share` (a live-SSE-driven approximation built
 * before token wiring existed, left in place since its own e2e suite
 * covers EV-P7-04's version-pinning behavior). This route is a one-shot
 * fetch of `GET /shared/{token}`'s pinned snapshot: no store, no SSE,
 * nothing to reconnect.
 */
export function SharedPlanView({ plan }: { plan: PlanDocument }) {
  const headerActions = (
    <Button asChild size="sm">
      <Link href="/">
        <Sparkles className="h-4 w-4" aria-hidden="true" />
        Plan your own
      </Link>
    </Button>
  );

  return (
    <main className="min-h-screen bg-surface-page">
      <div className="mx-auto max-w-5xl px-4 pt-4 sm:px-6">
        <AdvisoryBanner tone="neutral" icon="info" title="Shared, read-only view">
          You&apos;re viewing a shared trip plan, pinned to the moment it was shared.
        </AdvisoryBanner>
      </div>
      <PlanDocumentView plan={plan} headerActions={headerActions} />
    </main>
  );
}
