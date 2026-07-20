import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act, waitFor } from "@testing-library/react";
import { usePlanStore } from "@/lib/plan-store";
import { useTripStream } from "@/lib/use-trip-stream";
import { FULL_JOURNEY_SCRIPT, FULL_JOURNEY_QUESTION_FRAME_IDS, revisionReplyFrames, INITIAL_GENERATION_SCRIPT } from "@/lib/fixtures/sse-script";

/** Minimal EventTarget-based fake standing in for the browser's EventSource. */
class FakeEventSource extends EventTarget {
  static instances: FakeEventSource[] = [];
  url: string;
  constructor(url: string) {
    super();
    this.url = url;
    FakeEventSource.instances.push(this);
  }
  close = vi.fn();
  emit(type: string, data: unknown, lastEventId = "") {
    const event = new MessageEvent(type, { data: JSON.stringify(data), lastEventId });
    this.dispatchEvent(event);
  }
}

/**
 * EV-P6-01 (client): reconnect banner only appears after a 5s silence gap,
 * verified with fake timers rather than real waits.
 */
describe("useTripStream — live-mode silence watchdog", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubEnv("NEXT_PUBLIC_DATA_MODE", "live");
    FakeEventSource.instances = [];
    // @ts-expect-error test double, not the real EventSource
    globalThis.EventSource = FakeEventSource;
    usePlanStore.getState().reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it("stays 'open' under the 5s silence threshold, then flips to 'reconnecting' past it", () => {
    const { result } = renderHook(() => useTripStream("trip-123"));
    const es = FakeEventSource.instances[0];

    act(() => {
      es.emit("agent_status", { type: "agent_status", agent: "stays", message: "hi" }, "1");
    });
    expect(result.current.connection).toBe("open");

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(result.current.connection).toBe("open");

    act(() => {
      vi.advanceTimersByTime(2500); // total silence now 5.5s
    });
    expect(result.current.connection).toBe("reconnecting");
  });

  it("a fresh event resets the silence clock back to 'open'", () => {
    const { result } = renderHook(() => useTripStream("trip-123"));
    const es = FakeEventSource.instances[0];

    act(() => {
      es.emit("agent_status", { type: "agent_status", agent: "stays", message: "hi" }, "1");
      vi.advanceTimersByTime(5500);
    });
    expect(result.current.connection).toBe("reconnecting");

    act(() => {
      es.emit("agent_status", { type: "agent_status", agent: "stays", message: "still here" }, "2");
    });
    expect(result.current.connection).toBe("open");
  });

  it("ingests events into the plan store with the SSE lastEventId", () => {
    renderHook(() => useTripStream("trip-123"));
    const es = FakeEventSource.instances[0];

    act(() => {
      es.emit("done", { type: "done", plan_version: 7 }, "1");
    });

    expect(usePlanStore.getState().done).toBe(true);
    expect(usePlanStore.getState().planVersion).toBe(7);
  });
});

describe("useTripStream — fixture mode", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_DATA_MODE", "fixture");
    usePlanStore.getState().reset();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("reports 'open' immediately and completes the golden script", async () => {
    const { result } = renderHook(() => useTripStream("trip-fixture", { fixtureIntervalMs: 0 }));
    expect(result.current.connection).toBe("open");
    await vi.waitFor(() => expect(usePlanStore.getState().done).toBe(true));
  });
});

/**
 * Phase 7 §4.2/§4.3: the fixture pump must genuinely pause at a clarify
 * `question` frame (mirroring the real backend's `StateResult(wait=True)`)
 * and resume only when the caller explicitly advances it — this is what
 * lets the clarify UI actually control pacing instead of the whole
 * generation racing ahead while the user is still answering round 1.
 */
describe("useTripStream — fixture mode pause/resume at clarify questions", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_DATA_MODE", "fixture");
    usePlanStore.getState().reset();
    window.sessionStorage.clear();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("pauses after round 1's question frame and does not leak into round 2 or generation", async () => {
    const { result } = renderHook(() =>
      useTripStream("trip-pause-1", { fixtureIntervalMs: 0, script: FULL_JOURNEY_SCRIPT }),
    );

    await waitFor(() => expect(usePlanStore.getState().questionRound?.round).toBe(1));
    // Nothing past the pause point has leaked through: no round-2 questions
    // seen yet, generation hasn't started, plan isn't done.
    expect(usePlanStore.getState().done).toBe(false);
    expect(usePlanStore.getState().agentStatuses.profile_freeze).toBeUndefined();
    expect(usePlanStore.getState().lastEventId).toBe(FULL_JOURNEY_QUESTION_FRAME_IDS[0]);

    act(() => result.current.advanceFixtureScript());
    await waitFor(() => expect(usePlanStore.getState().questionRound?.round).toBe(2));
    expect(usePlanStore.getState().done).toBe(false);

    act(() => result.current.advanceFixtureScript());
    await waitFor(() => expect(usePlanStore.getState().done).toBe(true));
  });

  it("advanceFixtureScript is a no-op in live mode", () => {
    vi.stubEnv("NEXT_PUBLIC_DATA_MODE", "live");
    // @ts-expect-error minimal EventSource stand-in — this test only checks advanceFixtureScript's mode guard, not live streaming itself.
    globalThis.EventSource = class {
      addEventListener() {}
      removeEventListener() {}
      close() {}
    };
    const { result } = renderHook(() => useTripStream("trip-live-noop"));
    expect(() => result.current.advanceFixtureScript()).not.toThrow();
  });
});

describe("useTripStream — fixture mode reload recovery (EV-P7-01)", () => {
  const tripId = "trip-reload-recovery";

  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_DATA_MODE", "fixture");
    usePlanStore.getState().reset();
    window.sessionStorage.clear();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("a fresh mount for the same tripId fast-forwards through a checkpoint instead of restarting from frame 1", async () => {
    const first = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: INITIAL_GENERATION_SCRIPT }));
    await waitFor(() => expect(usePlanStore.getState().sectionsReady).toContain("stays"));
    const progressBeforeUnmount = usePlanStore.getState().lastEventId;
    expect(progressBeforeUnmount).toBeGreaterThan(0);
    first.unmount();

    // Simulate a real page reload: a brand new store (reset() runs again on
    // mount) and a brand new hook instance for the identical tripId.
    const second = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: INITIAL_GENERATION_SCRIPT }));
    // The checkpoint fast-forward is synchronous (no timers), so this holds
    // immediately, not just eventually.
    expect(usePlanStore.getState().lastEventId).toBeGreaterThanOrEqual(progressBeforeUnmount);
    await waitFor(() => expect(usePlanStore.getState().done).toBe(true));
    expect(usePlanStore.getState().plan).toBeTruthy();
    second.unmount();
  });

  it("reloading while paused mid-clarify restores the SAME pending round — never silently skips ahead to the next one", async () => {
    const first = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: FULL_JOURNEY_SCRIPT }));
    await waitFor(() => expect(usePlanStore.getState().questionRound?.round).toBe(1));
    first.unmount();

    const second = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: FULL_JOURNEY_SCRIPT }));
    // Must still be round 1 — a naive "fast-forward then always pump()"
    // implementation would have silently consumed round 2's question here.
    expect(usePlanStore.getState().questionRound?.round).toBe(1);
    expect(usePlanStore.getState().done).toBe(false);
    second.unmount();
  });

  it("reloading after DONE (post-revision) recovers the fully-revised state, not just the original compose", async () => {
    const first = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: INITIAL_GENERATION_SCRIPT }));
    await waitFor(() => expect(usePlanStore.getState().done).toBe(true));
    const preRevisionVersion = usePlanStore.getState().planVersion;

    act(() => {
      first.result.current.playFixtureFrames(revisionReplyFrames(usePlanStore.getState().lastEventId + 1));
    });
    await waitFor(() => expect(usePlanStore.getState().planVersion).toBe(preRevisionVersion + 1));
    first.unmount();

    const second = renderHook(() => useTripStream(tripId, { fixtureIntervalMs: 0, script: INITIAL_GENERATION_SCRIPT }));
    expect(usePlanStore.getState().planVersion).toBe(preRevisionVersion + 1);
    expect(usePlanStore.getState().plan?.days?.[1]?.activities?.[0]?.name).toBe("City Palace (self-paced, no guide)");
    second.unmount();
  });
});
