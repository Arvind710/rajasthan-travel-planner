import { describe, it, expect, beforeEach } from "vitest";
import { usePlanStore } from "@/lib/plan-store";
import { GOLDEN_TRIP } from "@/lib/fixtures/golden-trip";
import {
  INITIAL_GENERATION_SCRIPT,
  REVISION_SCRIPT,
  withDuplicates,
  withShuffledTail,
  withTruncation,
  framesAfter,
  type ScriptedFrame,
} from "@/lib/fixtures/sse-script";

/**
 * EV-P6-01 (EC-H-01, EC-F-09 client side): reducer fed sse_script variants
 * (duplicated, replayed-from-n, shuffled-within-tolerance) converges to the
 * same final PlanDocument as the un-mangled script in every case.
 */

function replay(frames: ScriptedFrame[]) {
  usePlanStore.getState().reset();
  for (const frame of frames) {
    usePlanStore.getState().ingestEvent(frame.event, frame.id);
  }
  return usePlanStore.getState();
}

describe("plan store reducer — EV-P6-01 convergence", () => {
  beforeEach(() => {
    usePlanStore.getState().reset();
  });

  it("normal script converges to the golden trip", () => {
    const state = replay(INITIAL_GENERATION_SCRIPT);
    expect(state.plan).toEqual(GOLDEN_TRIP);
    expect(state.done).toBe(true);
    expect(state.planVersion).toBe(GOLDEN_TRIP.plan_version);
  });

  it("duplicated frames (at-least-once delivery) are a no-op on repeat", () => {
    const state = replay(withDuplicates(INITIAL_GENERATION_SCRIPT));
    expect(state.plan).toEqual(GOLDEN_TRIP);
    expect(state.done).toBe(true);
  });

  it("shuffled-tail (bounded reordering) still converges", () => {
    const state = replay(withShuffledTail(INITIAL_GENERATION_SCRIPT));
    expect(state.plan).toEqual(GOLDEN_TRIP);
    expect(state.done).toBe(true);
  });

  it("reconnect replay (frames after lastEventId) reaches the same final state as an uninterrupted run", () => {
    const first = INITIAL_GENERATION_SCRIPT.slice(0, 8);
    usePlanStore.getState().reset();
    for (const frame of first) usePlanStore.getState().ingestEvent(frame.event, frame.id);
    const lastEventId = usePlanStore.getState().lastEventId;
    expect(lastEventId).toBe(8);

    // Simulate a server replay honoring Last-Event-ID: only frames > lastEventId arrive.
    const rest = framesAfter(INITIAL_GENERATION_SCRIPT, lastEventId);
    for (const frame of rest) usePlanStore.getState().ingestEvent(frame.event, frame.id);

    expect(usePlanStore.getState().plan).toEqual(GOLDEN_TRIP);
    expect(usePlanStore.getState().done).toBe(true);
  });

  it("three concurrent 'consumers' (independent stores) replaying the same script converge identically", () => {
    const a = replay(INITIAL_GENERATION_SCRIPT);
    const snapshotA = a.plan;
    const b = replay(withDuplicates(INITIAL_GENERATION_SCRIPT));
    const snapshotB = b.plan;
    const c = replay(withShuffledTail(withDuplicates(INITIAL_GENERATION_SCRIPT)));
    const snapshotC = c.plan;

    expect(snapshotA).toEqual(GOLDEN_TRIP);
    expect(snapshotB).toEqual(GOLDEN_TRIP);
    expect(snapshotC).toEqual(GOLDEN_TRIP);
  });

  it("truncated stream holds a valid partial state without throwing", () => {
    expect(() => replay(withTruncation(INITIAL_GENERATION_SCRIPT, 5))).not.toThrow();
    const state = usePlanStore.getState();
    expect(state.done).toBe(false);
    expect(state.plan).toBeNull();
    expect(Object.keys(state.agentStatuses).length).toBeGreaterThan(0);
  });

  it("a granular (non-root) patch applies correctly on top of an existing plan", () => {
    usePlanStore.getState().reset();
    usePlanStore.getState().replacePlan(GOLDEN_TRIP, GOLDEN_TRIP.plan_version ?? 3);
    for (const frame of REVISION_SCRIPT) usePlanStore.getState().ingestEvent(frame.event, frame.id);

    const state = usePlanStore.getState();
    expect(state.plan?.days?.[2]?.activities?.[0]?.name).toBe("Mehrangarh Fort (private guide)");
    // Everything else is untouched by the granular patch.
    expect(state.plan?.days?.[0]).toEqual(GOLDEN_TRIP.days?.[0]);
    expect(state.planVersion).toBe((GOLDEN_TRIP.plan_version ?? 3) + 1);
  });
});

/**
 * EV-P6-02 (EC-H-02): a patch targeting an absent path is buffered (not
 * partially applied), and an unresolved buffer past the grace window signals
 * a refetch is needed.
 */
describe("plan store reducer — EV-P6-02 patch buffering & refetch", () => {
  beforeEach(() => {
    usePlanStore.getState().reset();
  });

  it("a patch against a path that doesn't exist yet is buffered, not partially applied", () => {
    // No plan loaded yet — a granular patch (not a root replace) can't resolve.
    usePlanStore.getState().ingestEvent(
      { type: "plan_delta", json_patch: [{ op: "replace", path: "/days/0/theme", value: "Ghost update" }] },
      1,
    );
    const state = usePlanStore.getState();
    expect(state.plan).toBeNull(); // tree never partially applied
    expect(state.pendingPatches).toHaveLength(1);
  });

  it("checkPatchGrace reports 'ok' before the grace window, then 'refetch_needed' after", () => {
    usePlanStore.getState().ingestEvent(
      { type: "plan_delta", json_patch: [{ op: "replace", path: "/days/0/theme", value: "Ghost update" }] },
      1,
    );
    const receivedAt = usePlanStore.getState().pendingPatches[0].receivedAt;

    expect(usePlanStore.getState().checkPatchGrace(receivedAt + 100)).toBe("ok");
    expect(usePlanStore.getState().checkPatchGrace(receivedAt + 8001)).toBe("refetch_needed");
  });

  it("a buffered patch drains automatically once its dependency (the root doc) arrives", () => {
    usePlanStore.getState().ingestEvent(
      { type: "plan_delta", json_patch: [{ op: "replace", path: "/days/0/theme", value: "Ghost update" }] },
      1,
    );
    expect(usePlanStore.getState().pendingPatches).toHaveLength(1);

    usePlanStore.getState().ingestEvent({ type: "plan_delta", json_patch: [{ op: "replace", path: "/", value: GOLDEN_TRIP }] }, 2);

    const state = usePlanStore.getState();
    expect(state.pendingPatches).toHaveLength(0);
    expect(state.plan?.days?.[0]?.theme).toBe("Ghost update");
  });

  it("replacePlan (full refetch recovery) clears any stuck pending patches", () => {
    usePlanStore.getState().ingestEvent(
      { type: "plan_delta", json_patch: [{ op: "replace", path: "/days/0/theme", value: "Ghost update" }] },
      1,
    );
    expect(usePlanStore.getState().pendingPatches).toHaveLength(1);

    usePlanStore.getState().replacePlan(GOLDEN_TRIP, GOLDEN_TRIP.plan_version ?? 3);
    expect(usePlanStore.getState().pendingPatches).toHaveLength(0);
    expect(usePlanStore.getState().plan).toEqual(GOLDEN_TRIP);
  });
});
