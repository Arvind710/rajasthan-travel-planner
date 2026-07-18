# Phase 6 — Frontend Foundation & the Rajasthan Design System

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 6 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §5 (all) and problem-statement §11 (platform requirements). Definition of done = every box in §6. **This phase is where "world-class UI" is won or lost — the design system, not the screens.**

## 1 · Context capsule

Consumer travel product; the UI must feel like a modern editorial travel magazine crossed with Rajasthan's own palette — *never* like a default shadcn/Tailwind app. Art direction (from `architecture.md` §5.2, authoritative): sandstone/ivory base, Jodhpur indigo primary, marigold accent, deep maroon depth, generous whitespace; display serif (Fraunces) + grotesque (Inter); subtle jharokha-arch and block-print motifs at very low opacity. Frontend is a pure renderer of backend JSON (PlanDocument tree + SSE events); types are generated from the backend schemas — never hand-written.

## 2 · Starting state

Phase 0's bare Next.js scaffold + generated types in `frontend/lib/types/`. Backend (Phases 3–5) exposes the trip API + SSE; golden-trip fixture JSON exists in `evals/`. No design work yet.

## 3 · Objective & scope

**In:** design tokens + Tailwind v4 theme, font setup, themed component library with a dev gallery, API client + SSE hook + state stores, PlanDocument renderer primitives, motion foundations, a11y baseline.
**Out:** the five signature screens (Phase 7 — but every component they need is built and demo'd here), auth UI (8).

## 4 · Tasks

### 4.1 Design tokens (`frontend/design/tokens.css` + Tailwind v4 `@theme`)
Implement exactly; these are the design language (tune only with visual justification in the PR description):
```
--color-sand-50:#FBF8F1; --color-sand-100:#F6F0E4; --color-sand-200:#EDE3CF;
--color-ink-900:#211D17; --color-ink-700:#4A443A; --color-ink-500:#7A7264;
--color-indigo-700:#27406B; --color-indigo-600:#33548F; --color-indigo-100:#E3EAF6;  /* Jodhpur blue */
--color-marigold-500:#E8A13D; --color-marigold-600:#D18A22;                          /* accent, sparingly */
--color-maroon-700:#7A2E2E;  --color-verified:#3E7C4F; --color-flag:#B3722A;
--font-display:"Fraunces",serif; --font-sans:"Inter",system-ui;
type scale: display 56/40/32, h1 28, h2 22, h3 18, body 16, small 14, caption 12 (mobile-first; +20% ≥lg)
spacing: 4-base scale; radius: 10 (controls) / 16 (cards) / 24 (hero); shadows: 2 soft warm-tinted elevations
motion: --ease-out-soft cubic-bezier(.22,.61,.36,1); durations 150/300/600ms
```
Fonts via `next/font` (Fraunces variable + Inter variable, subset latin). Light theme only this phase (document a dark-ready token structure). Jharokha arch: one reusable SVG `clip-path`/mask component (`<ArchFrame>`) for imagery; block-print pattern as an inline SVG background at 3–5% opacity (`<PatternSurface>`).

### 4.2 Component library (`frontend/components/ui/`)
Theme shadcn/ui primitives to the tokens (button, card, input, textarea, accordion, dialog, tabs, tooltip, skeleton, badge, slider, toggle-group) — restyled so nothing looks stock. Then the product components, each with typed props bound to generated types:
- `QuickTapChip` (+ multi-select group) — clarify answers & persona chips
- `QuestionCard` — question, chips, free-text, "you decide" tertiary action
- `WhyExpandable` — inline rationale accordion; marigold "Why?" affordance; renders `NodeMeta.rationale` + links
- `VerificationBadge` — verified/stale/unverified/dead + `checked_at` tooltip ("price as of 12 Jul")
- `AgentChip` — agent icon + label + status (idle/working/done) with working shimmer
- `DayCard` — day theme header, time-block spine (clock times down the left), activity rows (duration/price/link/accessibility icons), meal slots, protected free-block styling, fatigue meter
- `StayCard` — image in `ArchFrame`, character tag, price band + timestamp, links, runner-up footnote slot
- `LedgerTable`, `ChecklistItem` (deadline urgency states), `TasteDialSlider` (0–10 with labelled poles), `SectionSkeleton` (magazine-feel loading blocks)
- `RouteMap` (MapLibre GL + free tiles): numbered city pins, arc polylines, day-layer toggle; lazy-loaded, `prefers-reduced-motion`-aware

### 4.3 Data layer (`frontend/lib/`)
- `api.ts`: thin typed client over the §4.5 endpoints (generated types; zod-parse responses in dev).
- `useTripStream.ts`: EventSource hook — typed event union, auto-reconnect with `Last-Event-ID`, heartbeat watchdog, reducer merging `plan_delta` JSON patches into a `PlanDocument` store (Zustand). TanStack Query for non-stream fetches.
- `fixtures.ts`: load a golden-trip PlanDocument + a recorded SSE event script from `evals/` so all UI work runs **without a backend** (`NEXT_PUBLIC_DATA_MODE=fixture|live`).

### 4.4 Dev gallery (`/dev/gallery`, dev-only route)
Every component above rendered in realistic states (loading/empty/error/long-content/mobile), driven by fixture data. This page is the review surface for design quality — treat it as a deliverable, not a scratchpad.

### 4.5 Accessibility & performance baseline
WCAG 2.1 AA: tokens contrast-checked (automate with a script or documented manual audit — indigo-on-sand and ink-on-sand pairs ≥ 4.5:1), focus-visible styles, keyboard operability on all interactive components, `prefers-reduced-motion` variants everywhere Framer Motion is used. Images via `next/image`. Bundle hygiene: MapLibre and Framer-heavy components dynamically imported.

## 5 · Deliverables
Tokens + theme, fonts, ~20 themed components, data layer + fixture mode, dev gallery, a11y/perf baseline, PROGRESS.md entry.

## 6 · Acceptance criteria
- [x] `pnpm build` + `tsc --noEmit` green; generated types untouched by hand (drift job still green — `events.ts` added to `gen:types`, all three generated files unedited).
- [x] `/dev/gallery` renders every listed component in ≥ 3 states, on 390 px and 1280 px viewports, from fixture data with zero backend running (verified via Playwright `responsive.spec.ts` + manual walk).
- [x] `DayCard` + `WhyExpandable` + `VerificationBadge` correctly render a full golden-trip day including rationale text and a `stale` verification state (Day 2 of `GOLDEN_TRIP`, gallery `#day-card`).
- [x] `useTripStream` unit-tested against the recorded SSE script: events reduce to the same PlanDocument as the fixture JSON; reconnect replays missed events (`tests/unit/plan-store-reducer.test.ts`, `tests/unit/use-trip-stream.test.tsx`).
- [x] Contrast audit passes for all token text/background pairs (report committed to `frontend/design/a11y-report.md`, 24/24 pass); keyboard-only walk of the gallery hits every control.
- [x] Lighthouse (mobile) on the gallery route: Performance ≥ 90, Accessibility ≥ 95 (measured 92–97 / 100 across warm runs — see PROGRESS.md variance note).
- [x] The stock-shadcn smell test, made concrete: default shadcn zinc/slate palette entirely absent from compiled CSS (grep the build output for zinc hex values); Fraunces visibly used for all display headings (`scripts/check-design-gates.mjs`, both PASS).

## 7 · Guardrails & anti-goals
No screen-building (Phase 7). No hand-edited generated types. No Google Fonts CDN (self-hosted via next/font). No heavy UI kits (MUI/AntD) and no additional component libraries. Marigold is an accent — if a gallery screenshot shows it dominating, dial it back. Never remove the reduced-motion paths to "simplify".

## 8 · Phase evaluation
Run `Docs/evals.md` §P6 (EV-P6-01…09) once this phase is implemented. Built and green as of 2026-07-18 — see PROGRESS.md entry for verify commands.

## 9 · On completion
PROGRESS.md entry, commits, repo green.
