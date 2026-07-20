import { test, expect } from "@playwright/test";

/**
 * EV-P7-04 (EC-H-11): share → owner revises → shared page still renders the
 * pinned version + "an update exists" hint; no mixed-version nodes.
 *
 * Real cross-session share-token pinning is Phase 8 scope (phase-7 §4's own
 * scope cut: "share-view read-only page — route only; token wiring lands in
 * Phase 8"). What's built and tested here is the frontend-side pinning
 * mechanism itself: a `/trip/[id]/share` viewer snapshots the plan the
 * moment it first completes and never silently re-renders a later revision
 * over it. `window.__planStore` is a dev/test-only bridge (never shipped in
 * production — see trip-page-client.tsx) standing in for "a revision event
 * arrives on this viewer's own live connection", which is exactly how a
 * real live-mode share viewer would learn about it.
 */
test.describe("EV-P7-04 — share view version pinning", () => {
  test("a share viewer pins the plan at load and shows no false 'update exists' banner on its own", async ({ page }) => {
    const tripId = `e2e-share-${Date.now()}`;
    await page.goto(`/trip/${tripId}/share`);
    await page.waitForLoadState("networkidle");

    await expect(page.getByText("Shared, read-only view")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" })).toBeVisible({ timeout: 15000 });

    // No revision has happened — the "update exists" hint must not appear.
    await expect(page.getByText("An update exists")).toHaveCount(0);
    // Read-only surface: no revision composer, no detail panel trigger.
    await expect(page.getByRole("button", { name: "Add more detail" })).toHaveCount(0);
    await expect(page.getByPlaceholder(/Ask for a change/)).toHaveCount(0);
  });

  test("a revision arriving after the share view loaded keeps the pinned content and surfaces the update hint — no mixed-version nodes", async ({
    page,
  }) => {
    const tripId = `e2e-share-revised-${Date.now()}`;
    await page.goto(`/trip/${tripId}/share`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" })).toBeVisible({ timeout: 15000 });

    // Simulate the owner's revision arriving on this viewer's own connection.
    await page.evaluate(() => {
      const store = (window as unknown as { __planStore: { getState: () => { lastEventId: number; ingestEvent: (e: unknown, id: number) => void } } })
        .__planStore;
      const start = store.getState().lastEventId + 1;
      store.getState().ingestEvent(
        { type: "plan_delta", json_patch: [{ op: "replace", path: "/at_a_glance/trip_theme", value: "Revised theme from owner" }] },
        start,
      );
      store.getState().ingestEvent({ type: "done", plan_version: 999 }, start + 1);
    });

    // Pinned: the heading is untouched by the later revision.
    await expect(page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" })).toBeVisible();
    await expect(page.getByText("Revised theme from owner")).toHaveCount(0);

    // The hint appears, and nothing on the page shows the new theme text —
    // i.e. no node reflects a mix of pinned and post-revision content.
    await expect(page.getByText("An update exists")).toBeVisible();
    expect(await page.getByText("Revised theme from owner").count()).toBe(0);
  });
});
