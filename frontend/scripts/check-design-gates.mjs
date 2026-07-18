#!/usr/bin/env node
/**
 * EV-P6-09 design gates (partial — contrast is scripts/check-contrast.mjs,
 * Lighthouse is run separately since it needs a running server):
 *  - grep the *built* CSS for stock shadcn/Tailwind zinc/slate hex or OKLCH
 *    values (the "stock-shadcn smell test", phase-6 §6) — must be zero.
 *  - confirm Fraunces is actually emitted as a font-family in the built CSS
 *    (proves next/font wired the variable through, not just declared it).
 *
 * Run against a fresh `pnpm build` output (`.next/static/css/*.css`).
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// Turbopack (this project's build engine, see next.config.ts) emits hashed
// CSS chunks under .next/static/chunks/*.css rather than webpack's
// .next/static/css/ — walk chunks (and the legacy css/ dir, if present) and
// take every .css file found.
function findCssFiles(dir) {
  let out = [];
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const entry of entries) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out = out.concat(findCssFiles(full));
    else if (entry.name.endsWith(".css")) out.push(full);
  }
  return out;
}

const cssFiles = findCssFiles(join(root, ".next", "static"));

if (cssFiles.length === 0) {
  console.error(`No CSS files found under ${join(root, ".next", "static")} — run \`pnpm build\` first.`);
  process.exit(2);
}

const css = cssFiles.map((f) => readFileSync(f, "utf8")).join("\n");

// Tailwind v4's default zinc/slate scale (OKLCH, the v4 default) plus the
// legacy hex values (in case any dependency still ships v3-style hex).
const ZINC_SLATE_MARKERS = [
  "zinc-50",
  "zinc-100",
  "zinc-200",
  "zinc-300",
  "zinc-400",
  "zinc-500",
  "zinc-600",
  "zinc-700",
  "zinc-800",
  "zinc-900",
  "zinc-950",
  "slate-50",
  "slate-500",
  "slate-900",
  "#71717a", // zinc-500 hex (v3)
  "#18181b", // zinc-900 hex (v3)
  "#64748b", // slate-500 hex (v3)
];

let failed = false;

const foundMarkers = ZINC_SLATE_MARKERS.filter((m) => css.toLowerCase().includes(m.toLowerCase()));
if (foundMarkers.length > 0) {
  console.error(`FAIL: stock zinc/slate markers found in built CSS: ${foundMarkers.join(", ")}`);
  failed = true;
} else {
  console.log("PASS: zero stock shadcn zinc/slate markers in built CSS.");
}

const hasFraunces = css.includes("Fraunces");
if (!hasFraunces) {
  console.error("FAIL: 'Fraunces' does not appear in the built CSS — display font may not be wired through.");
  failed = true;
} else {
  console.log("PASS: Fraunces present in built CSS font-family declarations.");
}

process.exit(failed ? 1 : 0);
