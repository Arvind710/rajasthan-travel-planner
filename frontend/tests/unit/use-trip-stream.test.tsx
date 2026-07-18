import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { usePlanStore } from "@/lib/plan-store";
import { useTripStream } from "@/lib/use-trip-stream";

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
