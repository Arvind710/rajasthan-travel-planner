import { create } from "zustand";
import type { PlanDocument } from "@/lib/types/plan";
import type { Event, ErrorEvent, NoticeEvent, QuestionItem } from "@/lib/types/events";
import { tryApplyPlanPatch, type PlanPatchOp } from "@/lib/plan-patch";
import { trackTelemetry } from "@/lib/telemetry";

export type LiveAgentStatus = "idle" | "working" | "done";

export interface AgentStatusState {
  status: LiveAgentStatus;
  city?: string | null;
  message: string;
}

export interface PendingPatch {
  ops: PlanPatchOp[];
  receivedAt: number;
}

/** Grace period (ms) a buffered, not-yet-applicable patch is retried before
 * a full refetch is triggered — EV-P6-02. */
export const PATCH_GRACE_MS = 8000;

/** Grace period (ms) the ordering buffer waits for the literal next integer
 * id before concluding the gap is permanent and flushing what it has, in
 * ascending order, anyway. `AgentTrace.id` (the real backend's event id) is
 * a single auto-increment PRIMARY KEY shared across every trip's rows, not
 * a per-trip sequence — a live trip's own event ids are strictly increasing
 * but essentially never contiguous (other trips' rows consume ids in
 * between), so a naive "wait for cursor+1" buffer stalls forever past the
 * very first event. Short, because for a single EventSource this is purely
 * defensive: the server already delivers one trip's own events in strict
 * commit order (see backend/app/orchestrator/bus.py's `history_since`
 * ORDER BY + the live queue's commit-before-enqueue publish()), so a real
 * gap here means "belongs to another trip," not "still in flight." */
export const ORDER_GRACE_MS = 2000;

interface BufferedEvent {
  event: Event;
  receivedAt: number;
}

export interface PlanStoreState {
  plan: PlanDocument | null;
  planVersion: number;
  done: boolean;
  agentStatuses: Record<string, AgentStatusState>;
  sectionsReady: string[];
  questionRound: { round: number; questions: QuestionItem[] } | null;
  notices: NoticeEvent[];
  errors: ErrorEvent[];
  pendingPatches: PendingPatch[];
  lastEventId: number;
  /** Events that arrived with an id ahead of the expected next id, held until the gap fills (or `checkOrderGrace` concludes it never will). */
  orderBuffer: Map<number, BufferedEvent>;
  /** json_patch paths from the most recent plan_delta *that arrived after the plan first completed* (i.e. a revision, not the initial COMPOSE) — drives the plan document's diff-highlight flash (phase-7 §4.4/§4.7). Empty for the initial compose. */
  lastRevisionPatchPaths: string[];

  /** Single entrypoint every transport (real SSE or fixture replay) feeds frames through. */
  ingestEvent: (event: Event, eventId: number) => void;
  /** Replace the whole plan (initial GET /plan, or a full-refetch recovery). */
  replacePlan: (plan: PlanDocument, version: number) => void;
  /** Called periodically by the consumer (useTripStream) to age out stuck patches. */
  checkPatchGrace: (now?: number) => "ok" | "refetch_needed";
  /** Called periodically by the consumer (useTripStream) to flush an ordering-buffer gap that's aged past `ORDER_GRACE_MS` — see that constant's doc comment. */
  checkOrderGrace: (now?: number) => void;
  reset: () => void;
}

function freshState() {
  return {
    plan: null as PlanDocument | null,
    planVersion: 0,
    done: false,
    agentStatuses: {} as Record<string, AgentStatusState>,
    sectionsReady: [] as string[],
    questionRound: null as { round: number; questions: QuestionItem[] } | null,
    notices: [] as NoticeEvent[],
    errors: [] as ErrorEvent[],
    pendingPatches: [] as PendingPatch[],
    lastEventId: 0,
    orderBuffer: new Map<number, BufferedEvent>(),
    lastRevisionPatchPaths: [] as string[],
  };
}

function applyOrderedEvent(
  event: Event,
  get: () => PlanStoreState,
  set: (partial: Partial<PlanStoreState>) => void,
) {
  switch (event.type) {
    case "agent_status": {
      const agentStatuses = { ...get().agentStatuses };
      agentStatuses[event.agent] = { status: "working", city: event.city ?? null, message: event.message };
      set({ agentStatuses });
      return;
    }
    case "question": {
      set({ questionRound: { round: event.round, questions: event.questions } });
      return;
    }
    case "section_ready": {
      const s = get();
      const sectionsReady = s.sectionsReady.includes(event.path) ? s.sectionsReady : [...s.sectionsReady, event.path];
      const agentStatuses = { ...s.agentStatuses };
      agentStatuses[event.path] = { status: "done", message: String(event.content), city: agentStatuses[event.path]?.city ?? null };
      set({ sectionsReady, agentStatuses });
      return;
    }
    case "plan_delta": {
      const ops = event.json_patch as PlanPatchOp[];
      const s = get();
      const isRevision = s.done; // plan already completed once — this delta is a revision, not the initial COMPOSE
      const attempt = tryApplyPlanPatch(s.plan, ops);
      if (!attempt.ok) {
        trackTelemetry({ name: "plan_patch_buffered", opCount: ops.length });
        set({ pendingPatches: [...s.pendingPatches, { ops, receivedAt: Date.now() }] });
        return;
      }
      // Successful application — try draining previously-buffered patches too,
      // in the order they were received, now that the tree may have grown.
      let nextPlan = attempt.doc;
      const stillPending: PendingPatch[] = [];
      for (const pending of s.pendingPatches) {
        const retry = tryApplyPlanPatch(nextPlan, pending.ops);
        if (retry.ok) {
          nextPlan = retry.doc;
        } else {
          stillPending.push(pending);
        }
      }
      set({
        plan: nextPlan,
        pendingPatches: stillPending,
        lastRevisionPatchPaths: isRevision ? ops.map((op) => op.path) : [],
      });
      return;
    }
    case "done": {
      set({ done: true, planVersion: event.plan_version });
      return;
    }
    case "error": {
      set({ errors: [...get().errors, event] });
      return;
    }
    case "notice": {
      set({ notices: [...get().notices, event] });
      return;
    }
  }
}

export const usePlanStore = create<PlanStoreState>((set, get) => ({
  ...freshState(),

  replacePlan: (plan, version) => set({ plan, planVersion: version, pendingPatches: [] }),

  reset: () => set(freshState()),

  checkPatchGrace: (now = Date.now()) => {
    const { pendingPatches } = get();
    if (pendingPatches.length === 0) return "ok";
    const oldest = Math.min(...pendingPatches.map((p) => p.receivedAt));
    if (now - oldest >= PATCH_GRACE_MS) {
      trackTelemetry({ name: "plan_patch_refetch_triggered", pendingCount: pendingPatches.length });
      return "refetch_needed";
    }
    return "ok";
  },

  ingestEvent: (event, eventId) => {
    const { lastEventId, orderBuffer } = get();

    // Duplicate (at-least-once delivery, or a replayed/duplicated fixture frame).
    if (eventId > 0 && eventId <= lastEventId) return;

    const nextBuffer = new Map(orderBuffer);
    if (eventId > 0) nextBuffer.set(eventId, { event, receivedAt: Date.now() });

    // Events without a usable positive id apply immediately in arrival order
    // rather than blocking forever: 0 = malformed/synthetic frame; negative =
    // the backend's ephemeral sentinel frames (bus.publish_ephemeral sends
    // id -2 for "this trip was just deleted" -- never persisted, never part
    // of the ordered history, and previously dropped here as a "duplicate").
    if (eventId <= 0) {
      applyOrderedEvent(event, get, set);
      return;
    }

    let cursor = lastEventId;
    let next = cursor + 1;
    while (nextBuffer.has(next)) {
      const queued = nextBuffer.get(next)!;
      nextBuffer.delete(next);
      applyOrderedEvent(queued.event, get, set);
      cursor = next;
      next += 1;
    }
    set({ lastEventId: cursor, orderBuffer: nextBuffer });
  },

  checkOrderGrace: (now = Date.now()) => {
    const { orderBuffer, lastEventId } = get();
    if (orderBuffer.size === 0) return;
    const oldest = Math.min(...[...orderBuffer.values()].map((b) => b.receivedAt));
    if (now - oldest < ORDER_GRACE_MS) return;

    // The literal next id never showed up within the grace window — on the
    // real backend that means it belongs to another trip's row (a
    // permanent gap, see ORDER_GRACE_MS's doc comment above), not a
    // delayed in-flight event. Apply everything currently held, in
    // ascending id order, and adopt the highest as the new watermark.
    trackTelemetry({ name: "order_buffer_gap_flushed", bufferedCount: orderBuffer.size });
    const ids = [...orderBuffer.keys()].sort((a, b) => a - b);
    let cursor = lastEventId;
    for (const id of ids) {
      applyOrderedEvent(orderBuffer.get(id)!.event, get, set);
      cursor = Math.max(cursor, id);
    }
    set({ lastEventId: cursor, orderBuffer: new Map() });
  },
}));
