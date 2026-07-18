"use client";

import * as React from "react";
import { usePlanStore } from "@/lib/plan-store";
import { getDataMode, loadGoldenSseScript } from "@/lib/fixtures";
import { tripStreamUrl, getPlan } from "@/lib/api";
import { trackTelemetry } from "@/lib/telemetry";
import type { Event } from "@/lib/types/events";

const EVENT_NAMES = ["agent_status", "question", "section_ready", "plan_delta", "done", "error", "notice"] as const;

/** Consumer-visible connection state, driven by both real socket state and the silence watchdog. */
export type StreamConnectionState = "connecting" | "open" | "reconnecting" | "closed";

const SILENCE_BANNER_MS = 5000;
const WATCHDOG_INTERVAL_MS = 1000;
const FIXTURE_FRAME_INTERVAL_MS = 250;

export interface UseTripStreamOptions {
  /** Fixture mode only: ms between scripted frames. 0 replays instantly (tests). */
  fixtureIntervalMs?: number;
}

export function useTripStream(tripId: string | null, options: UseTripStreamOptions = {}) {
  const ingestEvent = usePlanStore((s) => s.ingestEvent);
  const replacePlan = usePlanStore((s) => s.replacePlan);
  const checkPatchGrace = usePlanStore((s) => s.checkPatchGrace);
  const reset = usePlanStore((s) => s.reset);

  // Live-socket state only — never written to synchronously from an effect
  // body. Fixture mode never touches this; its "open" state is derived at
  // render time below instead (see `connection`).
  const [liveConnection, setLiveConnection] = React.useState<StreamConnectionState>("connecting");
  const lastActivityRef = React.useRef<number>(0);

  const dataMode = getDataMode();
  const connection: StreamConnectionState = dataMode === "fixture" ? "open" : liveConnection;

  React.useEffect(() => {
    reset();
    if (!tripId) return;

    if (dataMode === "fixture") {
      const interval = options.fixtureIntervalMs ?? FIXTURE_FRAME_INTERVAL_MS;
      const script = loadGoldenSseScript();
      let cancelled = false;
      let i = 0;

      const pump = () => {
        if (cancelled || i >= script.length) return;
        const frame = script[i++];
        lastActivityRef.current = Date.now();
        ingestEvent(frame.event, frame.id);
        if (i < script.length) {
          if (interval === 0) pump();
          else window.setTimeout(pump, interval);
        }
      };
      pump();

      return () => {
        cancelled = true;
      };
    }

    // Live mode: real EventSource. The browser natively resends
    // `Last-Event-ID` on its own automatic reconnects (SSE spec) — we don't
    // hand-roll that; we only layer a silence watchdog for the UI banner
    // (heartbeats keep the socket alive but never dispatch a JS event, so a
    // "still alive but quiet" gap up to SILENCE_BANNER_MS is expected).
    const es = new EventSource(tripStreamUrl(tripId));

    const onOpen = () => {
      lastActivityRef.current = Date.now();
      setLiveConnection("open");
    };
    const onError = () => {
      setLiveConnection("reconnecting");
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

    es.addEventListener("open", onOpen);
    es.addEventListener("error", onError);
    for (const [name, handler] of listeners) es.addEventListener(name, handler as EventListener);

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
      window.clearInterval(watchdog);
      es.removeEventListener("open", onOpen);
      es.removeEventListener("error", onError);
      for (const [name, handler] of listeners) es.removeEventListener(name, handler as EventListener);
      es.close();
      setLiveConnection("closed");
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tripId, dataMode]);

  return { connection };
}
