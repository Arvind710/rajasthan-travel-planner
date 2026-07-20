import type { PlanDocument } from "@/lib/types/plan";
import { GOLDEN_TRIP } from "@/lib/fixtures/golden-trip";
import { GOLDEN_PROFILE } from "@/lib/fixtures/golden-profile";
import { INITIAL_GENERATION_SCRIPT, FULL_JOURNEY_SCRIPT, type ScriptedFrame } from "@/lib/fixtures/sse-script";
import { ADVERSARIAL_PLAN } from "@/lib/fixtures/adversarial";

/**
 * `NEXT_PUBLIC_DATA_MODE=fixture|live` — every screen built in Phase 6/7 runs
 * entirely off this module with zero backend running, per phase-6 §4.3.
 */
export type DataMode = "fixture" | "live";

export function getDataMode(): DataMode {
  return process.env.NEXT_PUBLIC_DATA_MODE === "live" ? "live" : "fixture";
}

export function loadGoldenTrip(): PlanDocument {
  return GOLDEN_TRIP;
}

export function loadGoldenProfile() {
  return GOLDEN_PROFILE;
}

export function loadGoldenSseScript(): ScriptedFrame[] {
  return INITIAL_GENERATION_SCRIPT;
}

/** Phase 7: intake → 2-round clarify → the same generation sequence. Used by `/trip/[id]` in fixture mode. */
export function loadFullJourneySseScript(): ScriptedFrame[] {
  return FULL_JOURNEY_SCRIPT;
}

export function loadAdversarialPlan() {
  return ADVERSARIAL_PLAN;
}
