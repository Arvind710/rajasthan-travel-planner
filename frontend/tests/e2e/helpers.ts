import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";

/**
 * Answers every pending clarify question with "you decide" until the flow
 * leaves clarify (theatre or plan document reached) — fixture mode only.
 *
 * Two distinct race conditions matter here, not one:
 *  1. `.count()` never auto-waits (unlike `.click()`/`expect(...)`) — it's a
 *     synchronous snapshot of the current DOM. The fixture pump's first
 *     `question` frame lands ~750ms after mount (three prior frames each
 *     250ms apart), so checking count() immediately after navigation reads
 *     0 and the loop wrongly concludes "clarify is already done". Detecting
 *     "done" must be a bounded *wait*, not an instant check.
 *  2. Even once a button is genuinely present and clickable per Playwright's
 *     actionability rules, a Next.js dev build this component-heavy can
 *     still be mid-hydration — the click event dispatches fine but React's
 *     handler isn't wired up yet, so it silently no-ops. Retrying against
 *     an `expect(...).toHaveCount` assertion (which polls) rides out that
 *     window instead of assuming one click always lands.
 */
export async function completeClarifyWithYouDecide(page: Page, maxRounds = 8) {
  for (let round = 0; round < maxRounds; round++) {
    const button = page.getByRole("button", { name: "You decide for me" }).first();
    try {
      await button.waitFor({ state: "visible", timeout: 5000 });
    } catch {
      return; // no more questions showed up within a reasonable window — clarify is done
    }

    const before = await page.getByRole("button", { name: "You decide for me" }).count();
    for (let attempt = 0; attempt < 10; attempt++) {
      await button.click();
      try {
        await expect(page.getByRole("button", { name: "You decide for me" })).toHaveCount(before - 1, { timeout: 800 });
        break;
      } catch {
        // Click didn't register (likely hydration still settling) — retry.
      }
    }
  }
}

/** Starts a trip from the landing screen and drives it all the way to the completed plan document. */
export async function startAndCompleteTrip(page: Page, message = "Two friends, 5 days, forts and food, mid-range budget.") {
  await page.goto("/");
  await page.getByLabel("Tell us about your trip — in your own words").fill(message);
  await page.getByRole("button", { name: "Plan my trip" }).click();
  await page.waitForURL(/\/trip\/[^/]+$/);
  await completeClarifyWithYouDecide(page);
  await page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" }).waitFor({ timeout: 30000 });
}
