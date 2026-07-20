import type { Event, QuestionItem } from "@/lib/types/events";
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

/**
 * Phase 7 fixture data — the clarify round (§4.2) that precedes generation.
 * Round 1 mirrors the real ClarifyHandler's mix of a plan-sensitive
 * question, a pace question, an inferred-value confirmation (styled softer
 * by the UI's own text heuristic — "We're assuming... correct?"), and a
 * splurge question. Round 2 is deliberately shorter (mobility + iconic/
 * offbeat), matching the real handler's "ask only what's still missing"
 * shrinking-round behavior.
 */
export const CLARIFY_ROUND_1_QUESTIONS: QuestionItem[] = [
  {
    id: "q-dates",
    text: "When are you thinking of travelling, and for how many nights?",
    quick_options: ["Early Nov, 3 nights", "Late Dec, 5 nights", "Flexible — suggest a window"],
  },
  { id: "q-pace", text: "Relaxed, balanced, or packed pace?", quick_options: ["Relaxed", "Balanced", "Packed"] },
  {
    id: "q-dietary-confirm",
    text: "We're assuming non-vegetarian is fine for the group — correct?",
    quick_options: ["Yes, correct", "No, we're vegetarian"],
  },
  {
    id: "q-splurge",
    text: "Any one splurge you'd love — a palace stay, a hot-air balloon, a private dinner?",
    quick_options: ["A palace hotel night", "A hot-air balloon ride", "No particular splurge"],
  },
];

export const CLARIFY_ROUND_2_QUESTIONS: QuestionItem[] = [
  {
    id: "q-mobility",
    text: "Any mobility considerations we should plan around — stairs, long walks?",
    quick_options: ["No constraints", "Prefer minimal stairs/walking"],
  },
  {
    id: "q-offbeat",
    text: "More classic icons, or happy to trade some for offbeat gems?",
    quick_options: ["Mostly icons", "A mix", "Mostly offbeat"],
  },
];

/** A seasonal hard warning — rendered as a distinct marigold advisory banner, never a question (phase-7 §4.2). */
export const SEASONAL_ADVISORY_EVENT: Event = {
  type: "notice",
  code: "SEASONAL_WARNING",
  message:
    "Heads up: late-April dates put you right at the start of Rajasthan's brutal pre-monsoon heat — desert cities like Jaisalmer regularly exceed 42°C by midday, which will reshape outdoor scheduling toward early mornings and indoor afternoons.",
  resume_at: null,
};

/**
 * The full fixture-mode journey: intake → clarify (2 rounds, pausing at
 * each `question` frame for useTripStream's fixture pump to await an
 * external resume — see `advanceFixtureScript`) → the same generation
 * sequence as INITIAL_GENERATION_SCRIPT, renumbered to continue this
 * script's own id sequence. Used by the landing→plan-document Playwright
 * e2e journey and by `/trip/[id]` in fixture mode generally.
 */
export const FULL_JOURNEY_SCRIPT: ScriptedFrame[] = [
  { id: 1, event: { type: "agent_status", agent: "intake", message: "Reading your request..." } },
  { id: 2, event: SEASONAL_ADVISORY_EVENT },
  { id: 3, event: { type: "agent_status", agent: "intake", message: "Got it — let's fill in the gaps." } },
  { id: 4, event: { type: "question", round: 1, questions: CLARIFY_ROUND_1_QUESTIONS } },
  { id: 5, event: { type: "question", round: 2, questions: CLARIFY_ROUND_2_QUESTIONS } },
  { id: 6, event: { type: "agent_status", agent: "clarify", message: "That's everything we need — locking in your profile." } },
  { id: 7, event: { type: "agent_status", agent: "profile_freeze", message: "Profile locked in." } },
  { id: 8, event: { type: "agent_status", agent: "route_search", message: "Scouting the circuit..." } },
  {
    id: 9,
    event: {
      type: "agent_status",
      agent: "route_search",
      message: "Jaipur → Udaipur → Jodhpur follows the rail corridor, avoiding an Ajmer backtrack.",
    },
  },
  { id: 10, event: { type: "agent_status", agent: "local_intel", message: "Checking festivals and local notices..." } },
  { id: 11, event: { type: "section_ready", path: "local_intel", content: sectionContent("1 local notice found") } },
  { id: 12, event: { type: "agent_status", agent: "itinerary", message: "Building day-by-day itinerary..." } },
  { id: 13, event: { type: "section_ready", path: "itinerary", content: sectionContent("3 days planned") } },
  { id: 14, event: { type: "agent_status", agent: "stays", city: "Jaipur", message: "Checking hotels in Jaipur..." } },
  { id: 15, event: { type: "section_ready", path: "stays", content: sectionContent("3 item(s) ready") } },
  { id: 16, event: { type: "agent_status", agent: "transport", message: "Working out intercity legs..." } },
  { id: 17, event: { type: "section_ready", path: "transport", content: sectionContent("2 item(s) ready") } },
  { id: 18, event: { type: "agent_status", agent: "food", message: "Finding legendary local restaurants..." } },
  { id: 19, event: { type: "section_ready", path: "food", content: sectionContent("2 item(s) ready") } },
  { id: 20, event: { type: "agent_status", agent: "experiences", message: "Curating signature experiences..." } },
  { id: 21, event: { type: "section_ready", path: "experiences", content: sectionContent("1 item(s) ready") } },
  { id: 22, event: { type: "agent_status", agent: "budget_reconcile", message: "Contingency is the standard 10%; one line item runs above mid-range." } },
  { id: 23, event: { type: "agent_status", agent: "critic", message: "Quality review: no issues found." } },
  { id: 24, event: { type: "agent_status", agent: "verify", message: "Verified 9/9 link(s) (100% coverage)." } },
  {
    id: 25,
    event: {
      type: "notice",
      code: "VERIFY_STALE",
      message: "One price check is more than 30 days old; flagged as stale rather than dropped.",
      resume_at: null,
    },
  },
  { id: 26, event: { type: "plan_delta", json_patch: [{ op: "replace", path: "/", value: GOLDEN_TRIP }] } },
  { id: 27, event: { type: "done", plan_version: GOLDEN_TRIP.plan_version ?? 3 } },
];

/** The ids of `question` frames in FULL_JOURNEY_SCRIPT — the fixture pump pauses after each until externally resumed. */
export const FULL_JOURNEY_QUESTION_FRAME_IDS = FULL_JOURNEY_SCRIPT.filter((f) => f.event.type === "question").map(
  (f) => f.id,
);

/** A scripted revision reply for the "make day 4 lazier" / quick-action-chip demo in fixture mode. Ids are assigned at play time (see `lib/use-trip-stream.ts`'s `playFixtureFrames`), continuing the store's current lastEventId. */
export function revisionReplyFrames(startId: number): ScriptedFrame[] {
  return [
    {
      id: startId,
      event: {
        type: "plan_delta",
        json_patch: [{ op: "replace", path: "/days/1/activities/0/name", value: "City Palace (self-paced, no guide)" }],
      },
    },
    { id: startId + 1, event: { type: "done", plan_version: (GOLDEN_TRIP.plan_version ?? 3) + 1 } },
  ];
}
