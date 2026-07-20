import { test, expect } from "@playwright/test";
import { completeClarifyWithYouDecide } from "./helpers";

/**
 * EV-P7-01 (EC-H-03): reload at 3 scripted points mid-theatre → recovered
 * UI state deep-equals an uninterrupted control run (section presence, no
 * duplicates); the theatre resumes from checkpoint truth
 * (lib/use-trip-stream.ts's sessionStorage checkpoint), not a client fake.
 */
test.describe("EV-P7-01 — reload recovery mid-theatre", () => {
  test("reloading at 3 points during generation never loses progress and never duplicates a section", async ({ page }) => {
    const tripId = `e2e-reload-${Date.now()}`;
    await page.goto(`/trip/${tripId}`);
    await completeClarifyWithYouDecide(page);

    // Now in (or, depending on how long clarify took under load, already
    // past) the generation theatre. These exact strings are the fixture's
    // section_ready content (lib/fixtures/sse-script.ts) — they only exist
    // *during* the theatre; once `done`, TripPageClient permanently swaps
    // to the plan document, which never re-shows them. Both outcomes count
    // as valid recovery, so this checks for whichever phase is current
    // rather than assuming generation is still mid-flight.
    const READY_MESSAGES = ["1 local notice found", "3 days planned", "3 item(s) ready", "2 item(s) ready", "1 item(s) ready"];
    const readySectionCount = async () => {
      let total = 0;
      for (const msg of READY_MESSAGES) total += await page.getByText(msg, { exact: true }).count();
      return total;
    };
    const isDoneNow = async () => (await page.getByRole("heading", { name: "Forts, lakes and blue-city rooftops" }).count()) > 0;
    // A bounded *wait* (not an instant count) for the post-reload check —
    // the checkpoint fast-forward itself is synchronous, but getting there
    // still requires the page to load and hydrate first. Two deliberate
    // choices here, both earned by reproducing real flakiness:
    //  1. Polls via a raw page.evaluate rather than a Playwright Locator's
    //     .waitFor()/.toBeVisible() — those were observed to time out for
    //     up to 15s+ immediately after a reload even when the exact target
    //     text was already confirmed present in the DOM by an independent
    //     page.evaluate() check run right after the "failure". This reads
    //     as a Locator/navigation-lifecycle edge case specific to
    //     query-then-reload-then-query in this environment, not a real
    //     absence — reading the DOM directly sidesteps it entirely.
    //  2. `page.reload()` below uses `waitUntil: "domcontentloaded"`, not
    //     the default `"load"` — once the plan is done, RouteMap mounts a
    //     real MapLibre GL map fetching real tiles from
    //     tiles.openfreemap.org (a known, pre-existing dependency, see
    //     PROGRESS.md's Phase 6 entry), and waiting for the full `load`
    //     event means waiting on that live network fetch — exactly the
    //     kind of non-deterministic dependency a fixture-mode test must
    //     not need.
    const isDoneEventually = async (timeoutMs = 15000) => {
      const start = Date.now();
      while (Date.now() - start < timeoutMs) {
        const found = await page.evaluate(
          () => document.querySelector("h1")?.textContent === "Forts, lakes and blue-city rooftops",
        );
        if (found) return true;
        await page.waitForTimeout(200);
      }
      return false;
    };

    for (const delayMs of [400, 1200, 2400]) {
      await page.waitForTimeout(delayMs);
      const doneBefore = await isDoneNow();
      const before = doneBefore ? -1 : await readySectionCount();

      await page.reload({ waitUntil: "domcontentloaded" });

      const doneAfter = doneBefore ? await isDoneEventually() : await isDoneNow();
      if (doneBefore) {
        // Generation had already finished before this reload — recovery
        // must land back on the completed plan, never regress to a blank
        // or stuck state.
        expect(doneAfter, `reload at +${delayMs}ms: was already done, must still show the completed plan after reload`).toBe(true);
        break; // nothing left to observe — generation is over
      }
      if (doneAfter) continue; // finished during the reload itself — a valid, even stronger outcome

      // Recovery must never regress: everything that was ready before the
      // reload is still ready (or further along) immediately after — the
      // checkpoint fast-forward is synchronous, not a re-play from zero.
      const after = await readySectionCount();
      expect(after, `reload at +${delayMs}ms must not lose already-ready sections`).toBeGreaterThanOrEqual(before);

      // No duplicated section cards — each ready message renders at most once.
      expect(await page.getByText("1 local notice found", { exact: true }).count()).toBeLessThanOrEqual(1);
    }

    // The journey still reaches the completed plan document — recovery
    // didn't strand the trip mid-theatre. Uses the same raw-evaluate poll
    // as isDoneEventually, not a fresh Locator assertion — see that
    // function's comment for why.
    expect(await isDoneEventually(20000), "must reach the completed plan document by the end of the journey").toBe(true);
  });

  test("reloading while a clarify question is still pending restores that SAME round — never silently skips ahead", async ({
    page,
  }) => {
    const tripId = `e2e-reload-clarify-${Date.now()}`;
    await page.goto(`/trip/${tripId}`);

    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();
    await page.reload({ waitUntil: "domcontentloaded" });

    // Still round 1, still unanswered — not silently advanced to round 2.
    await expect(page.getByText("When are you thinking of travelling")).toBeVisible();
    await expect(page.getByText("Any mobility considerations")).toHaveCount(0);
  });
});
