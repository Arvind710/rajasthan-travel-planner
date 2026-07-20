import { test, expect } from "@playwright/test";

/**
 * EV-P7-05 (EC-H-12): offline mid-clarify (context.setOffline) → typed
 * answer preserved, banner shown, auto-submit on reconnect, zero data loss.
 */
test.describe("EV-P7-05 — offline mid-clarify", () => {
  test("a free-text answer typed while offline is preserved, banners the user, and auto-submits on reconnect", async ({
    page,
    context,
  }) => {
    const tripId = `e2e-offline-${Date.now()}`;
    await page.goto(`/trip/${tripId}`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();

    await context.setOffline(true);
    await expect(page.getByText("You're offline")).toBeVisible();

    const freeText = page.getByPlaceholder("Type a free-text answer…").first();
    const answerText = "Sometime in late November, around 6 nights";
    await freeText.fill(answerText);
    await freeText.locator("xpath=following::button[contains(., 'Send answer')]").first().click();

    // Still offline: the question must not have silently vanished/errored,
    // and the typed text must still be there (zero data loss).
    await page.waitForTimeout(300);
    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();
    await expect(freeText).toHaveValue(answerText);

    // Reconnect — the queued answer auto-submits without any further user action.
    await context.setOffline(false);
    await expect(page.getByText("You're offline")).toHaveCount(0, { timeout: 5000 });
    await expect(page.getByText(answerText)).toBeVisible({ timeout: 5000 });
    // The question text itself still appears (as the collapsed
    // AnsweredSummaryRow's caption) — what must be gone is the *open
    // question card* (its <h3> heading + "Continue"/"Send answer" form).
    await expect(page.getByRole("heading", { name: "When are you thinking of travelling, and for how many nights?" })).toHaveCount(0);
  });
});
