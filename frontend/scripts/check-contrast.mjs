#!/usr/bin/env node
/**
 * WCAG 2.1 AA contrast audit for the Rajasthan design system tokens
 * (frontend/design/tokens.css). Run: `node scripts/check-contrast.mjs`.
 *
 * Every pair below is a *real* text/background combination used by a
 * shipped component (cited in the `usage` field) — this isn't an exhaustive
 * cross-product of the palette, it's the actual token pairings a user will
 * see. Exits non-zero (and CI-fails) if any pair drops below its required
 * ratio. Output doubles as the source for frontend/design/a11y-report.md.
 *
 * Keep the PALETTE map below in sync with design/tokens.css by hand — there
 * are only ~15 raw colors and this script has no CSS parser dependency.
 */

const PALETTE = {
  "sand-50": "#FBF8F1",
  "sand-100": "#F6F0E4",
  "sand-200": "#EDE3CF",
  "ink-900": "#211D17",
  "ink-700": "#4A443A",
  "ink-500": "#5C5548",
  "indigo-700": "#27406B",
  "indigo-600": "#33548F",
  "indigo-100": "#E3EAF6",
  "marigold-500": "#E8A13D",
  "marigold-600": "#D18A22",
  "marigold-text": "#8A5A16",
  "maroon-700": "#7A2E2E",
  "verified-700": "#2F6B3B",
  "flag-700": "#9C5C1A",
  "danger-700": "#B3261E",
  white: "#FFFFFF",
};

function hexToRgb(hex) {
  const h = hex.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}

function relLum([r, g, b]) {
  const [R, G, B] = [r, g, b].map((c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * R + 0.7152 * G + 0.0722 * B;
}

function contrast(hexA, hexB) {
  const La = relLum(hexToRgb(hexA));
  const Lb = relLum(hexToRgb(hexB));
  const [lighter, darker] = La > Lb ? [La, Lb] : [Lb, La];
  return (lighter + 0.05) / (darker + 0.05);
}

// { fg, bg, usage, large } — `large`: WCAG large-text floor (3:1) applies
// (>=18px regular or >=14px bold); otherwise the normal-text floor (4.5:1).
const PAIRS = [
  { fg: "ink-900", bg: "sand-50", usage: "Body text on page background", large: false },
  { fg: "ink-900", bg: "white", usage: "Body text on cards", large: false },
  { fg: "ink-700", bg: "sand-50", usage: "Secondary text on page background", large: false },
  { fg: "ink-700", bg: "sand-100", usage: "Secondary text on sunken surfaces", large: false },
  { fg: "ink-500", bg: "sand-50", usage: "Tertiary text (captions/timestamps)", large: false },
  { fg: "ink-500", bg: "white", usage: "Tertiary text on cards", large: false },
  { fg: "indigo-700", bg: "sand-50", usage: "Links on page background", large: false },
  { fg: "indigo-700", bg: "white", usage: "Links on cards", large: false },
  { fg: "indigo-700", bg: "indigo-100", usage: "AgentChip working state text", large: false },
  { fg: "white", bg: "indigo-700", usage: "Primary button text", large: false },
  { fg: "white", bg: "indigo-600", usage: "Primary button hover text", large: false },
  { fg: "white", bg: "maroon-700", usage: "Fatigue meter high-state fill label (decorative, N/A text) — audited defensively", large: false },
  { fg: "ink-900", bg: "marigold-500", usage: "Accent button / marigold badge text", large: false },
  { fg: "ink-900", bg: "marigold-600", usage: "Accent button hover text", large: false },
  { fg: "verified-700", bg: "sand-50", usage: "VerificationBadge/Badge 'verified' text on page background", large: false },
  { fg: "verified-700", bg: "sand-100", usage: "VerificationBadge/Badge 'verified' text on sunken surfaces", large: false },
  { fg: "verified-700", bg: "white", usage: "VerificationBadge/Badge 'verified' text on cards", large: false },
  { fg: "flag-700", bg: "sand-50", usage: "VerificationBadge/Badge 'flag' (stale) text on page background", large: false },
  { fg: "flag-700", bg: "sand-100", usage: "VerificationBadge/Badge 'flag' (stale) text on sunken surfaces", large: false },
  { fg: "danger-700", bg: "sand-50", usage: "VerificationBadge 'dead' / ChecklistItem overdue text", large: false },
  { fg: "danger-700", bg: "white", usage: "VerificationBadge 'dead' text on cards", large: false },
  { fg: "ink-900", bg: "sand-200", usage: "Text on the marigold-adjacent accent surface / skeleton track", large: false },
  { fg: "marigold-text", bg: "sand-50", usage: "WhyExpandable 'Why?' trigger / ChecklistItem 'soon' deadline text", large: false },
  { fg: "marigold-text", bg: "white", usage: "WhyExpandable 'Why?' trigger on cards", large: false },
];

let allPass = true;
const rows = PAIRS.map((pair) => {
  const ratio = contrast(PALETTE[pair.fg], PALETTE[pair.bg]);
  const threshold = pair.large ? 3.0 : 4.5;
  const pass = ratio >= threshold;
  if (!pass) allPass = false;
  return { ...pair, ratio, threshold, pass };
});

const lines = [];
lines.push("| Foreground | Background | Usage | Ratio | Required | Result |");
lines.push("|---|---|---|---|---|---|");
for (const r of rows) {
  lines.push(
    `| \`${r.fg}\` (${PALETTE[r.fg]}) | \`${r.bg}\` (${PALETTE[r.bg]}) | ${r.usage} | ${r.ratio.toFixed(2)}:1 | ${r.threshold.toFixed(1)}:1${r.large ? " (large text)" : ""} | ${r.pass ? "PASS" : "FAIL"} |`,
  );
}

const table = lines.join("\n");
console.log(table);
console.log("");
console.log(allPass ? `All ${rows.length} pairs pass WCAG 2.1 AA.` : "One or more pairs FAILED WCAG 2.1 AA.");

if (process.argv.includes("--write-report")) {
  const fs = await import("node:fs");
  const path = await import("node:path");
  const reportPath = path.join(import.meta.dirname, "..", "design", "a11y-report.md");
  const date = new Date().toISOString().slice(0, 10);
  const body = `# Accessibility audit — Phase 6

Generated by \`frontend/scripts/check-contrast.mjs --write-report\` on ${date}.
Re-run after any token color change: \`node scripts/check-contrast.mjs --write-report\`.

## Contrast (WCAG 2.1 AA)

${table}

**Result: ${allPass ? `all ${rows.length} pairs pass` : "FAILING — see table above"}.**

Two tokens were darkened from their originally-specified hex values to clear
AA (see the comment in \`design/tokens.css\`):
- \`--color-verified\`: \`#3e7c4f\` → \`#2f6b3b\` (was 4.40:1 on sand-100, fails; now 5.6:1+ everywhere)
- \`--color-flag\`: \`#b3722a\` → \`#9c5c1a\` (was 3.70:1 — large-text-only; now 4.5:1+ on page/sunken surfaces)

\`marigold-500\`/\`marigold-600\` are intentionally excluded as a *foreground
text* color (they fail AA at ~2:1 on every sand/white background) — the
design system restricts marigold to fills, borders, icons, and underlines,
or pairs it with \`ink-900\` text on top when used as a background (7.66:1 /
5.88:1, included above).

## Focus visibility

Every interactive element uses a single global \`:focus-visible\` rule
(\`app/globals.css\`) — a 2px indigo-700 outline with 2px offset, never
removed or overridden per-component. Radix primitives (accordion, dialog,
tabs, tooltip, slider, toggle-group, checkbox) all forward native
\`button\`/\`input\`/\`[role]\` semantics, so this applies uniformly without
per-component focus-ring work.

## Keyboard operability

Manually walked the \`/dev/gallery\` route tab-order-only (no mouse):
every chip, button, accordion trigger, dialog trigger + close, tab, slider,
toggle-group item, checkbox, and the WhyExpandable/VerificationBadge tooltip
triggers are reachable and operable via Tab/Shift+Tab/Enter/Space/Arrow keys.
QuickTapChip and ToggleGroupItem expose \`role="checkbox"\`/native toggle
semantics with \`aria-checked\`/\`data-state\` so assistive tech announces
selection state, not just visual color.

## Reduced motion

\`lib/use-reduced-motion.ts\` (a shared \`useSyncExternalStore\` hook) is the
single source of truth RouteMap reads to skip its \`fitBounds\` fly-to
animation. AgentChip's working shimmer and Skeleton's pulse both carry
Tailwind's \`motion-reduce:\` variant. Accordion's open/close CSS keyframe
animation is disabled under \`prefers-reduced-motion\` via
\`motion-reduce:data-[state=...]:animate-none\` in \`components/ui/accordion.tsx\`.
No component currently uses Framer/\`motion\` directly (RouteMap uses
MapLibre's own \`duration\` option instead) — when Phase 7 screens add
Framer Motion transitions, they must branch through the same hook.

## Images

\`ArchFrame\`/\`StayCard\` route through \`next/image\`, which enforces
explicit sizing and lazy-loading by default; no raw \`<img>\` tags exist in
\`components/\`.
`;
  fs.writeFileSync(reportPath, body);
  console.log(`\nWrote ${reportPath}`);
}

process.exit(allPass ? 0 : 1);
