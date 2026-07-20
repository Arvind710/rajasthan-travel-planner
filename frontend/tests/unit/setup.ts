import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";

// Phase 7's fixture-mode reload-recovery checkpoint (lib/use-trip-stream.ts)
// persists to sessionStorage keyed by tripId — clear it between tests so one
// test's checkpoint can't fast-forward another test that happens to reuse
// the same tripId string.
afterEach(() => {
  window.sessionStorage.clear();
});
