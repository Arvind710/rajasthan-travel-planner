import type { Event } from "@/lib/types/events";
import { GOLDEN_TRIP } from "@/lib/fixtures/golden-trip";

export interface ScriptedFrame {
  id: number;
  event: Event;
}

/**
 * SectionReadyEvent.content is Pydantic `Any` on the backend (states.py
 * passes a plain `str`), but `Any` exports to an open-object JSON Schema
 * ({} — "accepts anything"), which json-schema-to-typescript renders as
 * `{[k: string]: unknown}` rather than `unknown`. A plain string is the real
 * runtime shape; this cast bridges that generated-type imprecision without
 * hand-editing lib/types/events.ts.
 */
function sectionContent(text: string): Record<string, unknown> {
  return text as unknown as Record<string, unknown>;
}

/**
 * A recorded-shaped SSE event script for the initial-generation flow. Mirrors
 * real backend sequencing (backend/app/orchestrator/states.py): agent_status
 * + section_ready pairs per SECTION_BUILD domain, then exactly one full-tree
 * plan_delta (`path: "/"`) at COMPOSE, then done. Used by useTripStream's
 * fixture mode and by the EV-P6-01 reducer property test (which additionally
 * derives duplicated / shuffled-tail / truncated variants from this base).
 */
export const INITIAL_GENERATION_SCRIPT: ScriptedFrame[] = [
  { id: 1, event: { type: "agent_status", agent: "local_intel", message: "Checking festivals and local notices..." } },
  { id: 2, event: { type: "section_ready", path: "local_intel", content: sectionContent("1 local notice found") } },
  { id: 3, event: { type: "agent_status", agent: "itinerary", message: "Building day-by-day itinerary..." } },
  { id: 4, event: { type: "section_ready", path: "itinerary", content: sectionContent("3 days planned") } },
  { id: 5, event: { type: "agent_status", agent: "stays", city: "Jaipur", message: "Checking hotels in Jaipur..." } },
  { id: 6, event: { type: "section_ready", path: "stays", content: sectionContent("3 item(s) ready") } },
  { id: 7, event: { type: "agent_status", agent: "transport", message: "Working out intercity legs..." } },
  { id: 8, event: { type: "section_ready", path: "transport", content: sectionContent("2 item(s) ready") } },
  { id: 9, event: { type: "agent_status", agent: "food", message: "Finding legendary local restaurants..." } },
  { id: 10, event: { type: "section_ready", path: "food", content: sectionContent("2 item(s) ready") } },
  { id: 11, event: { type: "agent_status", agent: "experiences", message: "Curating signature experiences..." } },
  { id: 12, event: { type: "section_ready", path: "experiences", content: sectionContent("1 item(s) ready") } },
  { id: 13, event: { type: "notice", code: "VERIFY_STALE", message: "One price check is more than 30 days old; flagged as stale rather than dropped.", resume_at: null } },
  { id: 14, event: { type: "plan_delta", json_patch: [{ op: "replace", path: "/", value: GOLDEN_TRIP }] } },
  { id: 15, event: { type: "done", plan_version: GOLDEN_TRIP.plan_version ?? 3 } },
];

/**
 * A short revision-flow script starting from an already-complete plan: one
 * granular JSON-patch op (not a full-tree replace) changing a single
 * activity name, then done at plan_version+1 — exercises the non-"/" patch
 * path distinctly from the full-replace path above.
 */
export const REVISION_SCRIPT: ScriptedFrame[] = [
  {
    id: 1,
    event: {
      type: "plan_delta",
      json_patch: [{ op: "replace", path: "/days/2/activities/0/name", value: "Mehrangarh Fort (private guide)" }],
    },
  },
  { id: 2, event: { type: "done", plan_version: (GOLDEN_TRIP.plan_version ?? 3) + 1 } },
];

/** Duplicates a handful of frames (at-least-once delivery) — reducer must be a no-op on repeats. */
export function withDuplicates(script: ScriptedFrame[]): ScriptedFrame[] {
  const out: ScriptedFrame[] = [];
  for (const frame of script) {
    out.push(frame);
    if (frame.id % 3 === 0) out.push(frame); // re-deliver every 3rd frame
  }
  return out;
}

/** Swaps adjacent frames near the tail (bounded reordering) — final state must still converge. */
export function withShuffledTail(script: ScriptedFrame[]): ScriptedFrame[] {
  const out = [...script];
  const n = out.length;
  if (n >= 2) {
    [out[n - 2], out[n - 1]] = [out[n - 1], out[n - 2]];
  }
  return out;
}

/** Cuts the stream short mid-way — reducer must hold a valid partial state, not throw. */
export function withTruncation(script: ScriptedFrame[], keep: number): ScriptedFrame[] {
  return script.slice(0, keep);
}

/** Frames after a given id — what a server replay honoring `Last-Event-ID` would send. */
export function framesAfter(script: ScriptedFrame[], lastEventId: number): ScriptedFrame[] {
  return script.filter((f) => f.id > lastEventId);
}
