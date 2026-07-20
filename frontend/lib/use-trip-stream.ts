"use client";

import * as React from "react";
import { usePlanStore } from "@/lib/plan-store";
import { getDataMode, loadGoldenSseScript } from "@/lib/fixtures";
import { tripStreamUrl, getPlan } from "@/lib/api";
import { trackTelemetry } from "@/lib/telemetry";
import type { Event } from "@/lib/types/events";
import type { ScriptedFrame } from "@/lib/fixtures/sse-script";

const EVENT_NAMES = ["agent_status", "question", "section_ready", "plan_delta", "done", "error", "notice"] as const;

/** Consumer-visible connection state, driven by both real socket state and the silence watchdog. */
export type StreamConnectionState = "connecting" | "open" | "reconnecting" | "closed";

const SILENCE_BANNER_MS = 5000;
const WATCHDOG_INTERVAL_MS = 1000;
const FIXTURE_FRAME_INTERVAL_MS = 250;
const CHECKPOINT_PREFIX = "trip-fixture-checkpoint:";

interface FixtureCheckpoint {
  index: number;
  /** Frames appended at runtime via `playFixtureFrames` (e.g. a revision reply) beyond the base script — persisted too, so a reload after a revision recovers the revised state, not just the original compose. */
  extraFrames?: ScriptedFrame[];
}

function checkpointKey(tripId: string): string {
  return `${CHECKPOINT_PREFIX}${tripId}`;
}

function readCheckpoint(tripId: string): FixtureCheckpoint | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(checkpointKey(tripId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as FixtureCheckpoint;
    return typeof parsed.index === "number" ? parsed : null;
  } catch {
    return null;
  }
}

function writeCheckpoint(tripId: string, checkpoint: FixtureCheckpoint): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(checkpointKey(tripId), JSON.stringify(checkpoint));
  } catch {
    // sessionStorage unavailable (e.g. private mode quota) — reload recovery
    // degrades to "start over", never a thrown error.
  }
}

/** Clears a trip's fixture-mode checkpoint — call once a trip reaches DONE, so a later reload doesn't fast-forward through a finished journey unnecessarily. */
export function clearFixtureCheckpoint(tripId: string): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(checkpointKey(tripId));
  } catch {
    /* ignore */
  }
}

export interface UseTripStreamOptions {
  /** Fixture mode only: ms between scripted frames. 0 replays instantly (tests). */
  fixtureIntervalMs?: number;
  /** Fixture mode only: overrides the default golden generation-only script (e.g. the clarify+generation FULL_JOURNEY_SCRIPT). */
  script?: ScriptedFrame[];
}

/**
 * Drives the plan store from either a real SSE connection or a scripted
 * fixture replay (EV-P6-01/EV-P7-01).
 *
 * Fixture-mode pausing: the pump stops advancing immediately after emitting
 * a `question` frame (mirrors the real backend's `StateResult(wait=True)` —
 * CLARIFY genuinely waits for a user answer before continuing) and resumes
 * only when the caller invokes `advanceFixtureScript()`. `playFixtureFrames`
 * appends additional frames once the base script is exhausted (used by the
 * fixture-mode revision-chat demo, EV-P5-X02-equivalent client behavior).
 *
 * Fixture-mode reload recovery (EV-P7-01): every consumed frame index is
 * checkpointed to `sessionStorage`; a fresh mount for the same `tripId`
 * fast-forwards through the checkpointed frames instantly (no faked delay,
 * per phase-7 §7 — this *is* the sanctioned test/dev fixture path, not a
 * live-mode timer fake) before resuming normal-speed playback. Live mode
 * needs no such bookkeeping: a fresh `EventSource` naturally reconnects with
 * no `Last-Event-ID`, and the backend's bus replays full history from event
 * 0 (EV-P3-11) — genuinely event-driven recovery, not a client-side fake.
 */
export function useTripStream(tripId: string | null, options: UseTripStreamOptions = {}) {
  const ingestEvent = usePlanStore((s) => s.ingestEvent);
  const replacePlan = usePlanStore((s) => s.replacePlan);
  const checkPatchGrace = usePlanStore((s) => s.checkPatchGrace);
  const checkOrderGrace = usePlanStore((s) => s.checkOrderGrace);
  const reset = usePlanStore((s) => s.reset);

  // Live-socket state only — never written to synchronously from an effect
  // body. Fixture mode never touches this; its "open" state is derived at
  // render time below instead (see `connection`).
  const [liveConnection, setLiveConnection] = React.useState<StreamConnectionState>("connecting");
  const lastActivityRef = React.useRef<number>(0);

  const dataMode = getDataMode();
  const connection: StreamConnectionState = dataMode === "fixture" ? "open" : liveConnection;

  // Fixture-pump bookkeeping, kept in refs so `pump`/`advanceFixtureScript`/
  // `playFixtureFrames` are stable across renders and callable outside the
  // mount effect.
  const fixtureCancelledRef = React.useRef(true);
  const fixtureIndexRef = React.useRef(0);
  const fixtureScriptRef = React.useRef<ScriptedFrame[]>([]);
  const fixtureIntervalRef = React.useRef(FIXTURE_FRAME_INTERVAL_MS);
  const fixtureTripIdRef = React.useRef<string | null>(null);
  // Tracks the one outstanding `setTimeout(pump, ...)`, if any, so the mount
  // effect's cleanup can cancel it explicitly. Without this, React
  // StrictMode's dev-only double-invoke (mount → cleanup → mount) leaves the
  // first mount's already-scheduled timeout alive; `fixtureCancelledRef`
  // alone doesn't stop it, because the second mount flips that same shared
  // ref back to `false` before the stale timeout fires — producing two
  // concurrent pump chains racing on the same `fixtureIndexRef`, which
  // blows straight through a clarify round's pause (each chain calls
  // `pump()` unconditionally; the "pause after a question frame" logic only
  // stops a chain from *scheduling itself*, it doesn't block an external
  // call). A real unmount mid-generation had the identical latent bug.
  const fixturePendingTimeoutRef = React.useRef<number | null>(null);
  // The base script's length at mount time — anything at/after this index
  // in `fixtureScriptRef.current` was appended at runtime via
  // `playFixtureFrames` (a revision reply) and needs to ride along in the
  // checkpoint, or a reload after a revision would recover only the
  // original compose, silently losing the revision (EV-P7-01).
  const fixtureBaseScriptLengthRef = React.useRef(0);

  function writeFixtureCheckpoint() {
    if (!fixtureTripIdRef.current) return;
    const extraFrames = fixtureScriptRef.current.slice(fixtureBaseScriptLengthRef.current);
    writeCheckpoint(fixtureTripIdRef.current, {
      index: fixtureIndexRef.current,
      extraFrames: extraFrames.length > 0 ? extraFrames : undefined,
    });
  }

  // A `function` declaration (not a `useCallback` const) so the recursive
  // self-call below is an ordinary named-function reference, not a
  // not-yet-initialized `const` access — `ingestEvent` is a stable Zustand
  // action identity, so this being recreated each render carries no
  // staleness risk despite not being memoized.
  function pump() {
    if (fixturePendingTimeoutRef.current !== null) {
      window.clearTimeout(fixturePendingTimeoutRef.current);
      fixturePendingTimeoutRef.current = null;
    }
    if (fixtureCancelledRef.current) return;
    const script = fixtureScriptRef.current;
    if (fixtureIndexRef.current >= script.length) return;
    const frame = script[fixtureIndexRef.current++];
    lastActivityRef.current = Date.now();
    ingestEvent(frame.event, frame.id);
    writeFixtureCheckpoint();
    if (fixtureIndexRef.current >= script.length) return;
    if (frame.event.type === "question") return; // pause — resumed via advanceFixtureScript()
    if (fixtureIntervalRef.current === 0) pump();
    else fixturePendingTimeoutRef.current = window.setTimeout(pump, fixtureIntervalRef.current);
  }

  /** Fixture mode only: resumes a paused pump (e.g. after a clarify answer). No-op in live mode / while already running. */
  function advanceFixtureScript() {
    if (dataMode !== "fixture") return;
    pump();
  }

  /** Fixture mode only: appends frames to the running script and resumes the pump (used once the base script has already finished — e.g. a revision-chat reply). */
  function playFixtureFrames(frames: ScriptedFrame[]) {
    if (dataMode !== "fixture") return;
    fixtureScriptRef.current = [...fixtureScriptRef.current, ...frames];
    pump();
  }

  React.useEffect(() => {
    reset();
    if (!tripId) return;

    if (dataMode === "fixture") {
      fixtureTripIdRef.current = tripId;
      fixtureIntervalRef.current = options.fixtureIntervalMs ?? FIXTURE_FRAME_INTERVAL_MS;
      const baseScript = options.script ?? loadGoldenSseScript();
      fixtureBaseScriptLengthRef.current = baseScript.length;

      const checkpoint = readCheckpoint(tripId);
      // A checkpoint's `extraFrames` (runtime `playFixtureFrames` calls —
      // e.g. a revision reply) ride along on top of the base script, so a
      // reload recovers the revised state, not just the original compose.
      const fullScript = checkpoint?.extraFrames ? [...baseScript, ...checkpoint.extraFrames] : baseScript;
      fixtureScriptRef.current = fullScript;
      fixtureCancelledRef.current = false;

      const startIndex = checkpoint ? Math.min(checkpoint.index, fullScript.length) : 0;
      // Fast-forward silently through already-seen frames (instant, no
      // delay — this is recovery, not a re-play performance), then resume
      // normal-speed playback from where the checkpoint left off.
      for (let i = 0; i < startIndex; i++) {
        const frame = fullScript[i];
        lastActivityRef.current = Date.now();
        ingestEvent(frame.event, frame.id);
      }
      fixtureIndexRef.current = startIndex;
      // If the checkpoint landed right after a `question` frame, the
      // pre-reload session was paused waiting for an answer — resuming
      // playback here would silently consume the *next* frame (e.g. round
      // 2's question) before the user ever saw round 1 again on reload.
      // Only continue the pump if we're not mid-pause.
      const lastFastForwardedFrame = startIndex > 0 ? fullScript[startIndex - 1] : null;
      if (!lastFastForwardedFrame || lastFastForwardedFrame.event.type !== "question") {
        pump();
      }

      return () => {
        fixtureCancelledRef.current = true;
        if (fixturePendingTimeoutRef.current !== null) {
          window.clearTimeout(fixturePendingTimeoutRef.current);
          fixturePendingTimeoutRef.current = null;
        }
      };
    }

    // Live mode: real EventSource. The browser natively resends
    // `Last-Event-ID` on its own automatic reconnects (SSE spec) — we don't
    // hand-roll that; we only layer a silence watchdog for the UI banner
    // (heartbeats keep the socket alive but never dispatch a JS event, so a
    // "still alive but quiet" gap up to SILENCE_BANNER_MS is expected). A
    // fresh page load (not a same-page reconnect) starts a brand new
    // EventSource with no Last-Event-ID, which the backend's bus treats as
    // "replay from 0" — full history, so UI state converges identically to
    // an uninterrupted run without any client-side fakery (EV-P7-01).
    const onOpen = () => {
      lastActivityRef.current = Date.now();
      setLiveConnection("open");
    };
    const listeners: Array<[string, (e: MessageEvent) => void]> = EVENT_NAMES.map((name) => [
      name,
      (e: MessageEvent) => {
        lastActivityRef.current = Date.now();
        setLiveConnection("open");
        try {
          const parsed = JSON.parse(e.data) as Event;
          const eventId = e.lastEventId ? Number(e.lastEventId) : 0;
          ingestEvent(parsed, Number.isFinite(eventId) ? eventId : 0);
        } catch {
          // Malformed frame — drop it; the ordering buffer + patch-grace
          // refetch below is the recovery path for anything this loses.
        }
      },
    ]);

    // The browser only auto-reconnects transient drops; a non-200 response
    // (e.g. the fresh-trip race where /stream 404s before the first
    // checkpoint lands) or a clean server close moves the EventSource to
    // CLOSED *permanently* — without re-creating it ourselves the page
    // would sit on "Getting started…" forever. `es`/`retryTimer` live in
    // closure state so cleanup always tears down the current instance.
    let es: EventSource | null = null;
    let retryTimer: number | null = null;
    let disposed = false;
    const onError = () => {
      setLiveConnection("reconnecting");
      if (es && es.readyState === EventSource.CLOSED && retryTimer === null) {
        retryTimer = window.setTimeout(() => {
          retryTimer = null;
          es?.close();
          connect();
        }, 2000);
      }
    };
    const connect = () => {
      if (disposed) return;
      es = new EventSource(tripStreamUrl(tripId));
      es.addEventListener("open", onOpen);
      es.addEventListener("error", onError);
      for (const [name, handler] of listeners) es.addEventListener(name, handler as EventListener);
    };
    connect();

    const watchdog = window.setInterval(() => {
      const silentFor = lastActivityRef.current === 0 ? 0 : Date.now() - lastActivityRef.current;
      setLiveConnection((current) => {
        if (silentFor >= SILENCE_BANNER_MS) {
          if (current !== "reconnecting") trackTelemetry({ name: "sse_reconnect_banner_shown" });
          return "reconnecting";
        }
        if (current === "reconnecting") trackTelemetry({ name: "sse_reconnect_banner_hidden" });
        return current === "connecting" ? current : "open";
      });

      checkOrderGrace();

      if (checkPatchGrace() === "refetch_needed") {
        getPlan(tripId)
          .then(({ plan }) => {
            if (plan) replacePlan(plan, plan.plan_version ?? 0);
          })
          .catch(() => {
            /* next watchdog tick retries */
          });
      }
    }, WATCHDOG_INTERVAL_MS);

    return () => {
      disposed = true;
      window.clearInterval(watchdog);
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      if (es) {
        es.removeEventListener("open", onOpen);
        es.removeEventListener("error", onError);
        for (const [name, handler] of listeners) es.removeEventListener(name, handler as EventListener);
        es.close();
      }
      setLiveConnection("closed");
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tripId, dataMode]);

  return { connection, advanceFixtureScript, playFixtureFrames };
}
