#!/usr/bin/env node
/**
 * EV-P6-09: Lighthouse (mobile) on the gallery route: Performance >= 90,
 * Accessibility >= 95.
 *
 * Run against a *production* build (dev-mode Turbopack overhead badly skews
 * the numbers): from frontend/,
 *
 *   NEXT_PUBLIC_ENABLE_GALLERY=true NEXT_PUBLIC_DATA_MODE=fixture pnpm build
 *   pnpm exec next start -p 3400 &
 *   node scripts/lighthouse-gallery.mjs
 *
 * Uses Playwright's own Chromium (already a devDependency) via
 * --remote-debugging-port rather than lighthouse's bundled ChromeLauncher,
 * which can't launch a browser in this sandboxed environment.
 */
import { chromium } from "@playwright/test";
import lighthouse from "lighthouse";
import fs from "node:fs";

const URL = process.env.LIGHTHOUSE_URL ?? "http://localhost:3400/dev/gallery";
const DEBUG_PORT = 9222;

const browser = await chromium.launch({ args: [`--remote-debugging-port=${DEBUG_PORT}`, "--no-sandbox"] });

const result = await lighthouse(URL, {
  port: DEBUG_PORT,
  output: ["json", "html"],
  onlyCategories: ["performance", "accessibility"],
  formFactor: "mobile",
  screenEmulation: { mobile: true, width: 390, height: 844, deviceScaleFactor: 2, disabled: false },
  throttlingMethod: "simulate",
});

fs.writeFileSync("./lighthouse-report.json", result.report[0]);
fs.writeFileSync("./lighthouse-report.html", result.report[1]);

const cats = result.lhr.categories;
const performance = Math.round(cats.performance.score * 100);
const accessibility = Math.round(cats.accessibility.score * 100);
console.log("Performance:", performance, performance >= 90 ? "PASS" : "FAIL");
console.log("Accessibility:", accessibility, accessibility >= 95 ? "PASS" : "FAIL");

await browser.close();
process.exit(performance >= 90 && accessibility >= 95 ? 0 : 1);
