import { test, expect } from "@playwright/test";

/**
 * EV-P6-05 (EC-H-09): prefers-reduced-motion → zero animated transforms
 * (getAnimations audit); progress info equivalence — same status text/chip
 * states as the motion run.
 */
test.describe("reduced motion", () => {
  test("no running animations on animated components (AgentChip, Accordion, Skeleton)", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/dev/gallery#why-expandable");
    await page.waitForLoadState("networkidle");

    // Open an accordion (animated open/close) and check no live animations remain.
    await page.locator("#why-expandable button", { hasText: "Why?" }).first().click();
    await page.waitForTimeout(50);

    const runningAnimations = await page.evaluate(() => {
      const all = document.body.getAnimations({ subtree: true });
      return all.filter((a) => a.playState === "running").length;
    });
    expect(runningAnimations).toBe(0);
  });

  test("chip/status text is identical with motion on vs reduced", async ({ page }) => {
    await page.goto("/dev/gallery#agent-chip");
    // .innerText() is a one-shot read with no auto-retry, unlike expect() —
    // wait for the lazy-mounted section's real content before reading it.
    await expect(page.locator("#agent-chip")).toContainText("AgentChip");
    const motionOnText = await page.locator("#agent-chip").innerText();

    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload();
    // Chrome doesn't reliably re-run hash-scroll on reload (it may restore
    // the prior scroll position instead), so don't lean on the lazy-mount's
    // own on-load geometry check here — scroll explicitly, which the
    // placeholder (still carrying id="agent-chip" until revealed) supports.
    await page.locator("#agent-chip").scrollIntoViewIfNeeded();
    await expect(page.locator("#agent-chip")).toContainText("AgentChip");
    const reducedText = await page.locator("#agent-chip").innerText();

    expect(reducedText).toBe(motionOnText);
  });
});
