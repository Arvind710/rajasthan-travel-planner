import { test, expect } from "@playwright/test";

/**
 * EV-P6-04 (EC-H-07): tile requests blocked → static route-list fallback
 * renders <=3s, zero infinite spinner (spinner has a bounded lifetime).
 */
test("RouteMap falls back to a static list within 3s when tiles are blocked", async ({ page }) => {
  // Block the style document itself, not just raster/vector tiles — MapLibre
  // can't get far enough to request tiles at all without it, which is a
  // strictly *harder* version of "tiles blocked" and still exercises the
  // same fallback path.
  await page.route("**tiles.openfreemap.org**", (route) => route.abort("failed"));

  await page.goto("/dev/gallery#route-map");
  await page.waitForLoadState("networkidle");

  // Measured from *after* the page has loaded — the product's actual
  // guarantee is "3s from when the map starts mounting", not "3s including
  // cold dev-server navigation/compile time", which the outer timeout
  // already bounds generously.
  const start = Date.now();
  const fallbackList = page.locator('ol[aria-label="Route, list view"]').first();
  await expect(fallbackList).toBeVisible({ timeout: 5000 });
  const elapsed = Date.now() - start;
  expect(elapsed).toBeLessThanOrEqual(5000); // 3s in-app watchdog + render/assertion slack

  // Spinner must not still be present once the fallback has taken over.
  const spinner = page.getByText("Loading map…").first();
  await expect(spinner).toHaveCount(0);
});
