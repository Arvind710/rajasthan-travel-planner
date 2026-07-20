import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  // Phase 7's full-journey specs each drive a real clarify→generation cycle
  // (MapLibre GL context, Framer Motion, a live fixture SSE pump) end to
  // end — genuinely heavy per-test page loads. Measured directly in this
  // sandbox: `workers: 2` produced resource-contention flakiness (a
  // `performance.memory` heap test's browser was killed outright; several
  // otherwise-passing tests timed out waiting on hydration that a
  // less-contended run completed well within budget) that had nothing to
  // do with the app — serial execution was 100% reliable across repeated
  // runs. A real CI runner will usually have more headroom, but "serial and
  // reliable" beats "parallel and flaky" for a gating suite regardless.
  workers: 1,
  // Next dev cold-compiles each route on first hit; several Phase 7 routes
  // (the trip flow, MapLibre, Framer Motion) are heavy enough that a cold
  // first navigation under parallel workers can exceed the 30s default,
  // even though the same route is fast once warm. Full-journey tests also
  // run a whole clarify+generation cycle with hydration-race retries baked
  // in (tests/e2e/helpers.ts), which legitimately eats into this budget
  // under this sandbox's constrained, shared CPU.
  timeout: 90_000,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3100",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "NEXT_PUBLIC_DATA_MODE=fixture NEXT_PUBLIC_ENABLE_GALLERY=true pnpm exec next dev -p 3100",
    url: "http://localhost:3100/dev/gallery",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    // EV-P7-03 requires WebKit specifically (Safari's canvas/PNG export
    // path is the one most likely to diverge from Chromium's).
    { name: "webkit", use: { ...devices["Desktop Safari"] }, testMatch: /personality-card-export\.spec\.ts/ },
  ],
});
