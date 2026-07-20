/**
 * Minimal telemetry emitter for Phase 6's client-side needs (buffered-patch /
 * refetch events per EV-P6-02). This is deliberately not the full §12
 * product-analytics event system (that's Phase 9 scope, EV-P9-05) — it's a
 * tiny subscribable sink so tests can assert an event fired without a real
 * backend.
 */
export type TelemetryEvent =
  | { name: "plan_patch_buffered"; opCount: number }
  | { name: "plan_patch_refetch_triggered"; pendingCount: number }
  | { name: "sse_reconnect_banner_shown" }
  | { name: "sse_reconnect_banner_hidden" }
  | { name: "order_buffer_gap_flushed"; bufferedCount: number };

type Listener = (event: TelemetryEvent) => void;

const listeners = new Set<Listener>();

export function trackTelemetry(event: TelemetryEvent): void {
  for (const listener of listeners) listener(event);
}

export function subscribeTelemetry(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
