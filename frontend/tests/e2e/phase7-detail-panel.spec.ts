import { test, expect } from "@playwright/test";
import { startAndCompleteTrip } from "./helpers";

/**
 * EV-P7-06 (EC-B-07/08, UI side): panel edit during questions → withdrawn
 * question disappears with an SSE-driven update; post-freeze edit attempt →
 * UI routes to revision chat with explanatory copy.
 *
 * The "withdrawn question disappears" half is server-driven (ClarifyHandler
 * re-ranking and re-emitting a `question` event with the now-answered slot
 * removed) — fixture mode's `PUT /profile` is a deliberate no-op (see
 * lib/trip-actions.ts), so that half needs a live backend and isn't
 * exercised here; the plan-store reducer already proves a *replacing*
 * `question` event updates the UI correctly (EV-P6-01). What's covered
 * below is the UI-owned half: the panel is reachable/editable pre-freeze
 * and correctly routes to revision chat post-freeze.
 */
test.describe("EV-P7-06 — detail panel vs. clarify/freeze state", () => {
  test("the detail panel is reachable and editable before PROFILE_FREEZE", async ({ page }) => {
    const tripId = `e2e-panel-clarify-${Date.now()}`;
    await page.goto(`/trip/${tripId}`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();

    await page.getByRole("button", { name: "Add more detail" }).click();
    await expect(page.getByRole("heading", { name: "Add more detail" })).toBeVisible();
    // Not frozen yet — no "locked in" banner, fields are editable.
    await expect(page.getByText("Trip details are locked in")).toHaveCount(0);

    // "Trip Fundamentals" is the first schema group and opens by default
    // (detail-panel.tsx's Accordion defaultValue) — no click needed, and
    // clicking its trigger would actually *close* it.
    // SchemaField's text-kind label is properly htmlFor-associated with its
    // input (components/product/schema-field.tsx) — getByLabel over a
    // fragile xpath following-axis search.
    const originInput = page.getByLabel("Origin", { exact: true });
    await originInput.fill("Mumbai");
    await expect(originInput).toHaveValue("Mumbai");

    // Merging must not disturb the still-open clarify flow underneath.
    await page.getByRole("button", { name: "Close" }).click();
    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();
  });

  test("after PROFILE_FREEZE, opening the panel shows the locked-in banner and routes to revision chat", async ({ page }) => {
    await startAndCompleteTrip(page);
    await page.keyboard.press("Escape"); // dismiss personality card

    await page.getByRole("button", { name: "Add more detail" }).click();
    await expect(page.getByText("Trip details are locked in")).toBeVisible();
    await expect(page.getByText("won't apply anymore")).toBeVisible();

    await page.getByRole("button", { name: "Go to revision chat" }).click();
    // Panel closes and the revision composer is in view.
    await expect(page.getByRole("heading", { name: "Add more detail" })).toBeHidden();
    await expect(page.getByPlaceholder(/Ask for a change/)).toBeInViewport();
  });
});
