import { test, expect } from "@playwright/test";
import * as fs from "node:fs";

/**
 * EV-P7-03 (EC-H-08, WebKit): personality-card export → non-blank PNG
 * (pixel-variance proxy: file size), correct fonts; failure path shows
 * retry UI, never a silent blank.
 */
test.describe("EV-P7-03 — personality card PNG export (WebKit)", () => {
  test("Save image downloads a real (non-blank) PNG", async ({ page }) => {
    await page.goto("/dev/gallery#personality-card");
    await page.getByRole("button", { name: "Open personality card" }).click();
    await expect(page.getByText("Your trip personality", { exact: true })).toBeVisible();

    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save image" }).click()]);

    const path = await download.path();
    expect(path, "download must actually complete to a file").toBeTruthy();
    const { size } = fs.statSync(path!);
    // A blank/solid-fill PNG of this element's size compresses to a few
    // hundred bytes at most; real gradient/text content is materially
    // larger — a non-blank-capture proxy that doesn't require a PNG
    // decoder dependency in this frontend project.
    expect(size, "downloaded PNG byte size (blank-capture proxy)").toBeGreaterThan(5000);

    await expect(page.getByText("Saved.")).toBeVisible();
  });

  test("the archetype heading renders in the display serif (Fraunces), not a fallback font", async ({ page }) => {
    await page.goto("/dev/gallery#personality-card");
    await page.getByRole("button", { name: "Open personality card" }).click();

    const heading = page.getByRole("heading", { level: 2 }).filter({ hasText: /Devotee|Romantic|Purist|Wanderer|Hunter|Tracker|Chaser|Completionist|Nomad|Seeker|Explorer/ });
    await expect(heading).toBeVisible();
    const fontFamily = await heading.evaluate((el) => getComputedStyle(el).fontFamily);
    expect(fontFamily).toContain("Fraunces");
  });

  test("a capture failure shows an explicit retry affordance, never a silent blank", async ({ page }) => {
    // Force html-to-image's dynamically-imported chunk to fail — the
    // capture path (personality-card.tsx's captureBlob) rejects, and the
    // component must surface that, not fail silently.
    await page.route("**/*html-to-image*", (route) => route.abort("failed"));

    await page.goto("/dev/gallery#personality-card");
    await page.getByRole("button", { name: "Open personality card" }).click();
    await page.getByRole("button", { name: "Save image" }).click();

    await expect(page.getByText("Couldn't create the image.")).toBeVisible({ timeout: 5000 });
    await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  });
});
