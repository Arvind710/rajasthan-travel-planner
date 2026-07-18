import { test, expect } from "@playwright/test";

/**
 * EV-P6-06 (EC-H-10): adversarial strings (300-char Devanagari name, ₹
 * amounts) render without mid-glyph clipping, and the Why?/expand affordance
 * stays reachable.
 *
 * EV-P6-07 (EC-H-06, XSS client leg): the adversarial_kb_rows-style
 * script-tag entity name renders as inert text — no script execution, no
 * dialog, no <script> element ever lands in the DOM.
 */

test.describe("adversarial content", () => {
  test("no unexpected dialog and no injected <script> element executes", async ({ page }) => {
    let dialogFired = false;
    page.on("dialog", async (dialog) => {
      dialogFired = true;
      await dialog.dismiss();
    });

    await page.goto("/dev/gallery#stay-card");
    await page.waitForLoadState("networkidle");

    expect(dialogFired, "no window.alert/confirm/prompt should ever fire from rendered content").toBe(false);

    const scriptTagCount = await page.evaluate(
      () => document.querySelectorAll('script:not([src]):not([type="application/json"])').length,
    );
    // Baseline count from Next.js's own inline hydration scripts must be
    // unaffected by the adversarial fixture — assert the payload string
    // never appears as an *executable* script body.
    const injectedScriptExists = await page.evaluate(() =>
      Array.from(document.querySelectorAll("script")).some((s) => s.textContent?.includes("alert(1)")),
    );
    expect(injectedScriptExists).toBe(false);
    expect(scriptTagCount).toBeGreaterThanOrEqual(0); // sanity: query itself didn't throw

    // The literal string must still be visible as *text* — proving it was
    // escaped, not stripped (stripping would be a silent data-loss bug).
    // toContainText auto-waits for the lazy-mounted section's real content.
    await expect(page.locator("#stay-card")).toContainText("<script>alert(1)</script> Haveli");
  });

  test("300-char Devanagari name renders without mid-glyph clipping and stays keyboard-reachable", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/dev/gallery#stay-card");
    await page.waitForLoadState("networkidle");

    const adversarialBlock = page.locator("#stay-card >> text=जयपुर").first();
    await expect(adversarialBlock).toBeVisible();

    // Clipping check: the text container's content must not overflow its own
    // box horizontally (wrapping is fine and expected; horizontal overflow
    // would mean glyphs are being cut off rather than wrapped).
    const overflowsHorizontally = await adversarialBlock.evaluate((el) => {
      const box = el.closest("article, div") ?? el;
      return box.scrollWidth > box.clientWidth + 1;
    });
    expect(overflowsHorizontally).toBe(false);

    // The Why? expand affordance on that same card must still be reachable.
    const whyTrigger = page.locator("#stay-card button", { hasText: "Why?" }).first();
    await whyTrigger.scrollIntoViewIfNeeded();
    await whyTrigger.click();
    await expect(whyTrigger).toHaveAttribute("data-state", "open");
  });

  test("₹ amounts render as visible text (no tofu/blank glyphs) in LedgerTable", async ({ page }) => {
    await page.goto("/dev/gallery#ledger-table");
    await expect(page.locator("#ledger-table")).toContainText("₹52,360");
  });
});
