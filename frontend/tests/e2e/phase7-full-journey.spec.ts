import { test, expect } from "@playwright/test";
import { startAndCompleteTrip } from "./helpers";

/**
 * EV-P7-08 (phase-7 §6 acceptance): the fixture-mode full journey — landing
 * → intake → scripted clarify → theatre plays the recorded SSE script →
 * complete plan document renders the golden trip → personality card opens
 * — plus keyboard-only completion of intake+clarify and the revision
 * diff-highlight.
 */
test.describe("EV-P7-08 — fixture-mode full journey", () => {
  test("landing → intake → clarify → theatre → plan document → personality card", async ({ page }) => {
    await startAndCompleteTrip(page);

    // Personality card auto-opened after PROFILE_FREEZE (phase-7 §4.5).
    await expect(page.getByText("Your trip personality", { exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByText("Your trip personality", { exact: true })).toBeHidden();

    // The reasoning layer and day-by-day are both present — the money screen.
    await expect(page.getByRole("heading", { name: "Why this plan" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Stays" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Budget ledger" })).toBeVisible();

    // Reopening the personality card from the plan header still works.
    await page.getByRole("button", { name: "Personality" }).click();
    await expect(page.getByText("Your trip personality", { exact: true })).toBeVisible();
  });

  test("revision quick-action chip produces a visible marigold diff flash", async ({ page }) => {
    await startAndCompleteTrip(page);
    await page.keyboard.press("Escape"); // dismiss the auto-opened personality card

    // QuickTapChip renders role="checkbox" (see components/product/quick-tap-chip.tsx), not "button".
    // Scroll into view *before* clicking — the composer sits at the very
    // bottom of a long page, and the flash is only ~3s (FLASH_MS in
    // lib/use-diff-highlight.ts), so click latency itself must be minimized
    // rather than eaten into the window we're trying to observe.
    const cheaperChip = page.getByRole("checkbox", { name: "Cheaper" });
    await cheaperChip.scrollIntoViewIfNeeded();
    await cheaperChip.click();

    // Check the flash first (tight window, right after the click), before
    // the slower text-content assertion would otherwise burn into it.
    const flashed = page.locator('[class*="ring-marigold-500"]').first();
    await expect(flashed).toHaveCount(1, { timeout: 2500 });
    await expect(page.getByText("City Palace (self-paced, no guide)")).toBeVisible();
    // It's brief, not permanent — clears on its own.
    await expect(flashed).toHaveCount(0, { timeout: 6000 });
  });

  test("keyboard-only: intake submit is Tab/Enter reachable, and every clarify question is answerable via keyboard focus alone", async ({
    page,
  }) => {
    await page.goto("/");
    await page.getByLabel("Tell us about your trip — in your own words").focus();
    await page.keyboard.type("Two friends, 5 days, forts and food, mid-range budget.");
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: "Plan my trip" })).toBeFocused();
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/trip\/[^/]+$/);

    for (let round = 0; round < 8; round++) {
      // .count() never auto-waits — the fixture pump's first `question`
      // frame lands ~750ms after mount, so an instant count() right after
      // navigation would misread "0" as "clarify already done" (see
      // helpers.ts's completeClarifyWithYouDecide for the same fix).
      const firstButton = page.getByRole("button", { name: "You decide for me" }).first();
      try {
        await firstButton.waitFor({ state: "visible", timeout: 5000 });
      } catch {
        break; // no more questions within a reasonable window — clarify is done
      }
      const before = await page.getByRole("button", { name: "You decide for me" }).count();

      // Reach it via real Tab presses (bounded), not a direct .focus() call
      // — proves the natural tab order actually lands on it, not just that
      // it's theoretically focusable.
      let reached = false;
      for (let tabPress = 0; tabPress < 25; tabPress++) {
        await page.keyboard.press("Tab");
        const focusedText = await page.evaluate(() => document.activeElement?.textContent?.trim() ?? "");
        if (focusedText === "You decide for me") {
          reached = true;
          break;
        }
      }
      expect(reached, `round ${round + 1}: "You decide for me" must be reachable via Tab`).toBe(true);

      // Retry the activation itself against a real state-change assertion —
      // a heavy dev-mode page can still be mid-hydration even once an
      // element is focusable, so one Enter press isn't guaranteed to land.
      for (let attempt = 0; attempt < 10; attempt++) {
        await page.keyboard.press("Enter");
        try {
          await expect(page.getByRole("button", { name: "You decide for me" })).toHaveCount(before - 1, { timeout: 800 });
          break;
        } catch {
          /* retry */
        }
      }
    }

    await expect(page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" })).toBeVisible({ timeout: 20000 });
  });
});
