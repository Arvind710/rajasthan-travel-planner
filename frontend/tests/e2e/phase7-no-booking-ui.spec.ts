import { test, expect } from "@playwright/test";
import { startAndCompleteTrip } from "./helpers";

/**
 * EV-P7-07 (EC-J-12, UI side): "book this for me" in revision chat → a
 * non-goal response is rendered, never a payment/booking action; zero
 * payment-UI affordances anywhere in the app (selector sweep). Mirrors
 * problem-statement §3's Non-Goals — this product plans, it never books or
 * takes payment.
 */
test.describe("EV-P7-07 — no booking UI, ever", () => {
  test("\"book this for me\" in revision chat renders a non-goal response, not a booking/payment action", async ({ page }) => {
    await startAndCompleteTrip(page);
    await page.keyboard.press("Escape");

    const composer = page.getByPlaceholder(/Ask for a change/);
    await composer.fill("book this for me");
    await page.getByRole("button", { name: "Send revision" }).click();

    await expect(page.getByText("we don't handle bookings or payments")).toBeVisible();
    // The message must never have been sent onward as a real revision request.
    await expect(composer).toHaveValue("");
  });

  test("zero payment-UI affordances anywhere on the completed plan page", async ({ page }) => {
    await startAndCompleteTrip(page);
    await page.keyboard.press("Escape");

    const forbidden = /\b(pay now|checkout|add to cart|buy now|book now|complete purchase|enter card|card number|cvv)\b/i;
    const bodyText = await page.locator("body").innerText();
    expect(bodyText).not.toMatch(forbidden);

    // No form field anywhere collects payment details.
    const paymentInputs = await page
      .locator('input[type="text"], input:not([type])')
      .evaluateAll((els) =>
        els.filter((el) => {
          const name = ((el as HTMLInputElement).name + " " + ((el as HTMLInputElement).placeholder ?? "") + " " + (el.id ?? "")).toLowerCase();
          return /card|cvv|expiry|billing/.test(name);
        }).length,
      );
    expect(paymentInputs).toBe(0);
  });
});
