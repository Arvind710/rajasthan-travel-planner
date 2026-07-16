# Phase 7 — The Five Signature Experiences

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 7 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §5.2 Phase D and problem-statement §6, §8. Definition of done = every box in §6. Build mobile-first (390 px), desktop as enhancement.

## 1 · Context capsule

Everything the screens need exists: a themed component library + fixture mode (Phase 6) and a full backend (Phases 3–5). This phase assembles the product's five make-or-break experiences. The emotional target: the 60–90 s generation wait (imposed by Groq rate limits) must feel like watching experts work, not waiting; the plan document must read like a magazine feature about *your* trip, with the reasoning layer one tap away everywhere (the trust engine — problem statement §8.2 says it must never be omitted).

## 2 · Starting state

Phases 0–6 shipped. `/dev/gallery` proves the components; fixture mode renders golden-trip data; live mode can hit the local backend.

## 3 · Objective & scope

**In:** landing/intake, clarify flow, generation theatre, plan document view, Trip Personality Card, the optional structured detail panel, revision chat, share-view read-only page (route only — token wiring lands in Phase 8). All screens work in fixture mode AND live mode.
**Out:** PDF/ics/auth/admin (Phase 8), SEO sample pages (9).

## 4 · Tasks

### 4.1 Landing / intake (`/`)
One cinematic screen: full-bleed Rajasthan image (self-hosted, color-graded to palette, `ArchFrame`-masked focal element), display-serif headline, a single large prompt textarea — *"Tell us about your trip — in your own words."* — with rotating placeholder examples (4–5 real ones from problem-statement §6.1, cycling every 4 s, paused on focus), persona quick-tap chips below (from §4 personas) that append starter text rather than replace user input. Submit → `POST /trips` → route to `/trip/[id]`. Above the fold on mobile; zero nav clutter (logo + one "How it works" anchor). Graceful image loading (blur placeholder).

### 4.2 Clarify flow (in `/trip/[id]`)
`question` SSE events render as a stack of `QuestionCard`s (staggered entrance, 60 ms): quick-tap chips + free text + "you decide" per card; inferred-value confirmations styled as gentle confirmations, not questions ("We're assuming vegetarian — correct?"). Answer submission → `POST /messages`, cards collapse to a compact answered-summary row (editable until PROFILE_FREEZE). Round 2 (if any) appears the same way. Seasonal hard warnings (May desert etc.) render as a distinct marigold advisory banner, not a question.

### 4.3 Generation theatre (the make-or-break moment)
Layout: left/main = plan skeleton (`SectionSkeleton` blocks in document order); rail (bottom sheet on mobile) = `AgentChip` roster. Driven purely by SSE: `agent_status` events light chips + show live captions ("🏨 Checking hotels in Udaipur…", with city names from the event payload); `section_ready`/`plan_delta` events replace skeletons with real sections (fade+rise, 300 ms, stagger children); `RouteMap` draws the circuit arc-by-arc as routing lands. Include: elapsed-time-aware reassurance copy (>45 s: "verifying live links…"), `error` event → friendly degradation banner (plan continues with flags, per backend behaviour), reconnect banner on SSE drop with auto-retry. Reduced-motion: crossfades only. **Prototype against the recorded SSE script first** (deterministic timing), then verify live.

### 4.4 Plan document (`/trip/[id]`, post-generation — the money screen)
Editorial magazine layout, one continuous scroll with sticky day-nav (horizontal chip rail on mobile, side rail on desktop):
- **Hero:** trip theme one-liner (display serif), route summary, nights-per-city strip, budget-vs-estimate dial, best-single-decision highlight.
- **Why this plan:** the §8.2 reasoning section incl. rejected-options ("Bikaner dropped: …") rendered as struck-through-then-explained rows.
- **Days:** `DayCard` sequence; sunrise/sunset callouts; `WhyExpandable` on every material decision; fatigue meter; "if you're tired, skip X" footnote.
- **Stays / Logistics / Budget / Practical / Contingencies:** their §8.4–§8.8 structures using Phase-6 components; booking checklist with deadline-urgency accents; every price shows its `VerificationBadge` timestamp.
- **Map sync:** scroll-spy — active day highlights its pins/arc; tapping a pin scrolls to the activity.
- `plan_delta` after revisions: changed nodes flash a brief marigold highlight (diff made visible).

### 4.5 Trip Personality Card
After PROFILE_FREEZE, an interstitial card while generation runs (dual purpose: delight + perceived speed): archetype name from a deterministic taste-vector → archetype mapping table (~12 archetypes, e.g. "Slow-Burn Romantic with a street-food streak" — define the table in code with rules), top-3 interest glyphs, the two most distinctive dials visualized, palette-on-brand share layout. "Save image" via client-side canvas export (`html-to-image`), native share sheet on mobile. Dismissible, reopenable from the plan header.

### 4.6 Structured detail panel
Slide-over ("Add more detail — optional") available from intake and trip screens until PROFILE_FREEZE: **schema-generated form** from `GET /meta/schema` — groups §5.1–§5.7 as accordion sections, dials → `TasteDialSlider`, enums → chip groups, numbers/dates → appropriate inputs, every field showing its provenance state (explicit/inferred/unknown) when known. Merges via `PUT /profile`. Must never block the chat path (§6.3: entirely optional).

### 4.7 Revision chat
Persistent composer docked under the plan ("swap day 2 afternoon", "cheaper hotel in Udaipur"): sends to `/messages`, streams the re-plan via the same theatre mechanics scoped to affected sections (others stay static), diff highlight on completion. Quick-action chips for common edits (cheaper / lazier / more offbeat) mapped to canned phrasings.

## 5 · Deliverables
All screens above in fixture + live modes, archetype mapping table, updated gallery states for any new components, PROGRESS.md entry.

## 6 · Acceptance criteria
- [ ] **Fixture-mode full journey** (no backend): landing → intake → scripted clarify → theatre plays the recorded SSE script → complete plan document renders a golden trip → personality card exports a PNG. Recorded as a Playwright e2e test (`pnpm test:e2e`).
- [ ] **Live-mode smoke** (backend in replay mode): same journey against `localhost:8000` completes; revision "make day 4 lazier" updates only day-4 UI with visible diff highlight.
- [ ] Mobile 390 px: every screen usable without horizontal scroll; theatre rail behaves as bottom sheet; day-nav chips scrollable.
- [ ] Interruption honesty: killing the SSE connection mid-generation shows the reconnect banner and recovers via `Last-Event-ID` (test by toggling the mock stream).
- [ ] Detail panel is schema-generated: adding a dummy field to the backend schema + regenerating types surfaces it in the panel with **zero** frontend code changes (prove in a test or documented demo).
- [ ] A11y: keyboard-only completion of intake + clarify; focus management on card collapse; reduced-motion path verified for the theatre.
- [ ] Lighthouse (mobile) on landing and plan routes: Performance ≥ 85, Accessibility ≥ 95; no layout shift on section fill-in (CLS < 0.1).

## 7 · Guardrails & anti-goals
No new visual language — tokens and components from Phase 6 only (new components allowed, new colors/fonts not). The "Why?" layer must never be buried behind a global toggle — inline per decision. Don't fake the theatre with timers in live mode — it must be genuinely event-driven (fixture script is for tests/dev). No blocking modals during generation. Don't implement PDF/auth/share tokens yet.

## 8 · Phase evaluation
Run `Docs/evals.md` §P7 (EV-P7-01…08) once this phase is implemented. Not yet built as of 2026-07-16.

## 9 · On completion
PROGRESS.md entry, commits, repo green (incl. e2e).
