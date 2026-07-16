# Problem Statement: AI-Powered Multi-Agent Travel Planner for Rajasthan

## 1. Vision

Build a production-ready web application that acts as a **personal travel designer for Rajasthan** — not a generic itinerary generator. A traveller describes their trip in plain natural language; the system converses with them like a knowledgeable local expert, asks sharp clarifying questions, and then orchestrates a team of specialised AI agents to produce a deeply personalised, taste-driven, fully reasoned travel plan — complete with day-by-day itineraries, hotel and transport recommendations with live links, budget breakdowns, and the *why* behind every decision.

The differentiator is **taste and reasoning**. Anyone can list "Jaipur → Jodhpur → Udaipur". This product should feel like a well-travelled friend who knows that the Mehrangarh Fort is best at opening time before the tour buses arrive, that a heritage haveli in Jaisalmer beats a chain hotel for this particular couple, and that driving Jodhpur → Jaisalmer at 2 pm in May is a mistake — and it should *explain* all of this to the user.

## 2. The Problem

Travellers planning a Rajasthan trip today face a fragmented, low-trust experience:

1. **Generic itineraries.** Blog posts and existing planners produce the same "Golden Triangle + Udaipur" template for everyone — a honeymooning couple, a family with a grandmother, and a solo backpacker get nearly identical plans.
2. **No reasoning.** Tools output *what* to do but never *why*, so users can't evaluate or trust the plan, and can't adapt it when circumstances change.
3. **Ignored constraints.** Real trips are shaped by dozens of interacting variables — season, festivals, mobility limits, dietary rules, budget philosophy, travel-time tolerance, crowd aversion — that no form-based planner captures and no single-shot LLM prompt reliably weighs.
4. **Fragmented logistics.** Users bounce between 10+ tabs (MakeMyTrip, IRCTC, Google Maps, TripAdvisor, hotel sites, blogs) to assemble one trip, with no single artifact tying decisions together.
5. **Stale or hallucinated information.** LLM-only planners invent hotel names, quote outdated prices, and recommend monuments on their closed days. Production quality demands verified, linked, current data.
6. **High input friction OR low personalisation — never both solved.** Long forms capture detail but users abandon them; chat is frictionless but under-specified. The product must combine conversational ease with structured depth.

## 3. Goals and Non-Goals

### Goals

- Accept **free-form natural language** as the primary input; extract structured intent from it automatically.
- Run an **adaptive clarifying-question loop** that asks only the questions whose answers would materially change the plan (never a fixed questionnaire).
- Offer an **optional structured detail panel** where power users can fill in any of the variables in Section 5 to enrich their prompt — always optional, never blocking.
- Use a **multi-agent architecture** where specialised agents (routing, accommodation, food, budget, events, verification, taste-critic) collaborate and debate to converge on a plan.
- Produce an **output as detailed as the input model**: full itinerary, per-decision rationale, verified links for hotels/transport/restaurants/activities, budget ledger, contingencies, and booking checklist.
- Ground all factual claims (prices, availability, timings, distances) in **live data sources**, with verification before presentation.
- Be **production-ready**: fast, observable, cost-controlled, secure, mobile-first, and resilient to LLM failure modes.

### Non-Goals (Phase 1)

- Direct payment processing / acting as an OTA (link out to booking platforms instead).
- Destinations outside Rajasthan (architecture should be region-extensible, but Rajasthan depth beats breadth).
- Real-time in-trip replanning (Phase 2 — see Section 10).

## 4. Target Users

| Persona | Description | What they need most |
|---|---|---|
| International first-timer | 7–14 days, wants iconic Rajasthan, anxious about logistics, food safety, scams | Hand-holding, safety notes, verified bookings, cultural context |
| Domestic weekender | 2–4 days from Delhi/Mumbai/Bangalore, knows India well | Efficient routing, weekend crowd avoidance, driving/train logistics |
| Honeymoon / anniversary couple | Experience-led, budget-flexible on splurge moments | Romance-curated stays (palace hotels, lakeside), privacy, pacing |
| Multi-generational family | Kids + seniors, mobility and dietary constraints | Low-fatigue pacing, accessible hotels, Jain/veg food certainty |
| Backpacker / solo traveller | Budget-tight, social, offbeat-seeking | Hostels, local transport, safety (esp. solo women), hidden gems |
| Photography / culture enthusiast | Festivals, crafts, architecture, golden-hour timing | Event calendars, shoot timing, artisan access, offbeat villages |
| Luxury traveller | Palace on Wheels, Aman-i-Khás, Oberoi-tier | Rarity, exclusivity, seamless private logistics |

## 5. Traveller Inputs: The Complete Variable Model

This is the master schema of variables the system should understand. **All of it can be inferred from natural language or elicited via clarifying questions; the structured panel simply exposes it directly.** Variables are grouped, with notes on why each matters for Rajasthan specifically.

### 5.1 Trip Fundamentals

| Variable | Details | Why it matters |
|---|---|---|
| Travel dates | Fixed dates, or flexible window ("sometime in November") | Rajasthan is brutally seasonal: Oct–Mar is peak; Apr–Jun exceeds 45 °C; Jul–Sep is monsoon (Udaipur is beautiful, desert less so) |
| Date flexibility | ±days willing to shift | Enables festival alignment (Pushkar Mela, Jaisalmer Desert Festival, Teej, Gangaur, Diwali) and price optimisation |
| Trip duration | Nights available in Rajasthan | Determines feasible circuit (3 cities vs 6); drives the "depth vs breadth" trade-off |
| Origin city & country | Where the trip starts | Determines entry point (Jaipur/Udaipur/Jodhpur airports, Delhi + train/drive), visa needs, jet-lag buffer |
| Entry / exit preferences | Open-jaw allowed? Must return to origin airport? | Open-jaw (fly into Jaipur, out of Udaipur) removes backtracking and saves 1–2 days |
| Onward travel | Is Rajasthan part of a larger India trip? | Affects routing (e.g., continue to Agra/Delhi/Mumbai) |

### 5.2 Traveller Composition & Constraints

| Variable | Details | Why it matters |
|---|---|---|
| Group size & composition | Adults, children (ages), infants, seniors | Room configurations, activity suitability (camel safaris with toddlers?), pacing |
| Mobility & accessibility | Wheelchair use, limited stamina, inability to climb stairs | Forts involve steep ramps/stairs; many havelis have no lifts; this reshapes the entire sightseeing plan |
| Health considerations | Heat sensitivity, allergies, medical needs, pregnancy | Summer heat, dust, long drives; proximity to good hospitals (Jaipur/Jodhpur/Udaipur have them, Jaisalmer less so) |
| Dietary profile | Veg / non-veg / Jain / vegan / halal / gluten-free / allergies; street-food adventurousness (1–5) | Rajasthan is excellent for vegetarians and Jain food; street-food tolerance changes restaurant curation entirely |
| Languages spoken | English, Hindi, others | Guide selection, self-drive feasibility, comfort in offbeat areas |
| Nationality / residency | Passport, OCI, etc. | Visa guidance, dual-pricing at monuments (foreigner ticket rates), SIM/eSIM advice |
| Solo-female-traveller mode | Explicit safety-first preference | Hotel neighbourhood selection, transport choices (avoid late-night arrivals), verified drivers |
| Special occasion | Honeymoon, anniversary, birthday, proposal, babymoon | Unlocks curated moments: private dinners at Jag Mandir, cake arrangements, room upgrades to request |
| Prior India / Rajasthan experience | First timer vs repeat visitor | Repeat visitors get offbeat weighting (Bundi, Shekhawati, Barmer) over the classic circuit |

### 5.3 Budget & Spend Philosophy

| Variable | Details | Why it matters |
|---|---|---|
| Total budget & currency | Absolute cap or comfortable range; includes/excludes flights to India | Anchor for every downstream decision |
| Budget style | Backpacker / mid-range / premium / luxury / mixed | "Mixed" is common and high-taste: hostels most nights + one palace-hotel splurge |
| Splurge priorities | Where they'd overspend: stay, food, experiences, shopping | A ₹2L budget looks completely different if the splurge is a night at Taj Lake Palace vs a hot-air balloon over Amer |
| Per-category comfort bands | e.g., ≤₹8k/night hotels, ≤₹1.5k/meal | Fine-grained filtering for the accommodation and dining agents |
| Payment preferences | Cards vs cash comfort, need for advance-payment-free bookings | Rural Rajasthan is cash-heavy; refundable-rate preference affects hotel links offered |

### 5.4 Interests, Taste & Style (the "high taste" core)

| Variable | Details | Why it matters |
|---|---|---|
| Interest weights | Forts & palaces, desert & dunes, wildlife (Ranthambore tigers, Bharatpur birds, leopards at Jawai), food, crafts & textiles, spirituality & temples, architecture & stepwells, photography, nightlife, wellness/ayurveda, rural life | Weighted scoring — not binary tags — so a 9/10 food + 3/10 forts traveller gets a food-led plan that still hits Amber Fort |
| Iconic ↔ offbeat dial | 0 = only famous sights, 10 = hidden gems only | Governs whether the plan includes Bundi, Shekhawati painted havelis, Kuldhara, Osian, Jawai vs the classic five cities |
| Pace | Relaxed (1–2 activities/day) ↔ packed (dawn-to-dusk) | The single biggest driver of itinerary density and city count |
| Crowd tolerance | Loves buzz ↔ crowd-averse | Timing of monument visits (Amber at 8 am vs noon), weekday vs weekend city sequencing, avoiding peak-season Pushkar |
| Luxury ↔ authenticity dial | Polished comfort vs raw local immersion | Palace hotel vs family homestay; car with driver vs local train segments |
| Guided ↔ independent | Wants guides/tours vs self-exploration | Whether the plan includes licensed guides, walking tours, or self-guided routes |
| Morning person / night owl | Preferred activity windows | Sunrise at Gadisar Lake vs late starts; evening cultural shows (Dharohar, Chokhi Dhani) |
| Shopping interests | Block prints (Bagru/Sanganer), blue pottery, mojris, gems, carpets, antiques — and budget for it | Dedicated market time, artisan-workshop visits, scam warnings (gem scams in Jaipur) |
| Photography intent | Casual / enthusiast / professional (drone rules, permits) | Golden-hour scheduling, monument photography fees, drone restrictions near forts/borders |
| Ethical preferences | Elephant-ride avoidance, responsible desert camps, animal-welfare stance | Excludes Amer elephant rides in favour of jeep; selects certified camel-welfare safari operators |
| Nightlife & evening style | Rooftop dinners, bars, cultural performances, quiet evenings | Evening slots are half the trip's memory-making; must be curated, not left blank |
| Wellness | Spa, yoga, ayurveda interest | Adds spa blocks, selects hotels with notable spas |

### 5.5 Accommodation Preferences

| Variable | Details | Why it matters |
|---|---|---|
| Property character | Heritage haveli / palace hotel / boutique / chain / hostel / homestay / desert camp / eco-lodge | Rajasthan's signature is heritage stays — matching character to traveller is a core taste decision |
| Star / quality band | Minimum acceptable standard | Filtering |
| Must-have amenities | Pool (crucial Mar–Jun), AC, lift, bathtub, connecting rooms, EV charging | Hard filters |
| Location preference | Old-city immersion vs quiet outskirts; lake view (Udaipur), fort view (Jodhpur/Jaisalmer) | Walkability vs serenity trade-off; view rooms are a top splurge lever |
| One-splurge-night flag | A single iconic stay within an otherwise modest trip | Extremely common pattern; the planner should proactively propose the best-value splurge |
| Desert camp preference | Luxury camp vs basic; Sam vs quieter Khuri dunes | Big quality variance; taste-critical choice |

### 5.6 Transport & Logistics Preferences

| Variable | Details | Why it matters |
|---|---|---|
| Intercity mode preference | Private car + driver (the Rajasthan default), self-drive, trains, buses, flights, Palace on Wheels | Cost, comfort, and experience differ enormously; trains (e.g., Jaisalmer–Jodhpur) can be experiences themselves |
| Max drive tolerance per day | Hours / km cap | Jodhpur–Jaisalmer is ~5 h; Jaipur–Jaisalmer ~10 h — a hard constraint on routing |
| Road-trip appetite | Enjoys drives with stops vs point-to-point | Enables scenic detours: Kishangarh dumping yard (surreal marble lake), stepwells en route |
| Intracity preference | Auto/e-rickshaw, cab apps (availability varies by city), walking, cycle tours | City-day logistics |
| Arrival/departure buffers | Red-eye tolerance, earliest checkout | Prevents plans that look good on paper but start with a 4 am arrival + fort climb |

### 5.7 Contextual & Environmental Inputs (system-gathered, user-confirmable)

- **Season & weather forecast** for the travel window (heat, monsoon, winter-morning fog affecting drives).
- **Festival & event calendar**: Pushkar Camel Fair, Jaisalmer Desert Festival, Teej, Gangaur, Ranakpur/Mount Abu events, Holi/Diwali — both as opportunities (align!) and warnings (hotel prices triple, crowds surge).
- **Monument operational data**: opening days/hours, ticket prices (Indian/foreigner), online booking links, closed days (e.g., some sites on festivals).
- **Wildlife park windows**: Ranthambore zone bookings open ~90 days ahead; park closed Jul–Sep for core zones — a hard scheduling constraint the user likely doesn't know.
- **Local realities**: strikes/bandhs, road closures, weather advisories at plan time.

## 6. Interaction Model

### 6.1 Natural-Language-First Input

The landing experience is a single prompt box: *"Tell us about your trip — in your own words, any language."* Example: "We're two couples in our 30s, foodies, 8 days in late November, we hate rushing, budget around ₹60k per person without flights, one of us can't handle spicy food."

An **Intent Extraction Agent** parses this into the Section 5 schema, marking each variable as: `explicit` (user stated), `inferred` (derived with confidence score), or `unknown`.

### 6.2 Adaptive Clarifying Questions

A **Clarification Agent** examines the schema and asks only high-information-value questions — those whose answers would change the plan materially. Rules:

- Maximum 3–5 questions per round, one or two rounds; never a 20-field interrogation.
- Questions are ranked by *plan sensitivity* (e.g., dates and mobility beat pillow preference).
- Each question offers quick-tap options plus free text ("Relaxed / Balanced / Packed — or tell us").
- Inferred values are surfaced for confirmation, not re-asked ("We're assuming vegetarian since you mentioned Jain food — correct?").
- Users can always answer "you decide" — the system then applies persona-based defaults and *tells the user which defaults it chose*.

### 6.3 Optional Structured Detail Panel

Alongside chat, an expandable "Add more detail" panel exposes the full Section 5 variable set as a beautifully organised form (grouped, with sensible defaults and sliders for the taste dials). Anything filled here merges into the same schema. **Entirely optional** — the system must produce excellent plans from chat alone.

### 6.4 Iteration Loop

After the plan is delivered, the user can converse to revise it: "swap the second Jodhpur day for Osian", "find a cheaper hotel in Udaipur", "make day 4 lazier". Edits trigger only the affected agents (see Section 7), not a full replan, and the diff is shown clearly.

## 7. Multi-Agent Architecture

Each agent has a narrow mandate, its own tools/data sources, and produces structured, auditable output. An **Orchestrator** coordinates them, resolves conflicts, and enforces budgets (money, latency, tokens).

| Agent | Mandate | Key tools / data |
|---|---|---|
| **Intent Extraction Agent** | Parse NL input into the traveller schema with confidence scores | LLM + schema validation |
| **Clarification Agent** | Rank information gaps by plan-sensitivity; generate minimal question sets | Sensitivity heuristics + LLM |
| **Traveller Profile Agent** | Maintain the canonical profile; merge chat, form, and past-trip data; compute the taste vector | Profile store |
| **Destination & Routing Agent** | Select cities/regions and sequence them into a feasible circuit; optimise for open-jaw, drive-time caps, and depth-vs-breadth | Distance matrix, road-time data (not straight-line!), routing optimiser |
| **Itinerary Agent** | Build day-by-day, block-by-block schedules respecting pace, opening hours, golden hours, crowd curves, and rest needs | Monument/activity DB, sunrise/sunset API, crowd heuristics |
| **Accommodation Agent** | Shortlist 2–3 stays per city matched to character, budget band, and location preference; fetch live prices and links | Hotel APIs / booking-platform search, review aggregation |
| **Transport & Logistics Agent** | Plan every leg: flights, trains (with class advice and booking-window warnings), car-with-driver quotes, transfers, buffer times | Flight/rail APIs, IRCTC booking windows, taxi-fleet rate cards |
| **Food & Dining Agent** | Curate breakfasts/lunches/dinners and street-food stops per dietary profile and adventurousness; reservations advice | Restaurant data, review signals, dietary filters |
| **Experiences Agent** | Match activities to the taste vector: safaris, craft workshops, cooking classes, heritage walks, ballooning, zip-lining at Mehrangarh, cultural shows | Activity/operator DB with ethics tags |
| **Local Intelligence & Events Agent** | Festivals, closures, weather, safety advisories, local norms for the exact travel window | Event calendars, weather API, news signals |
| **Budget Agent** | Allocate spend across categories per splurge philosophy; keep a running ledger; flag overruns and propose trade-offs ("dropping one desert-camp night funds the Lake Palace dinner") | Pricing data from other agents |
| **Taste Critic Agent** | Adversarial reviewer: scores the draft plan against the profile ("day 3 is generic", "this hotel clashes with their authenticity dial", "two forts back-to-back will fatigue them") and demands revisions | LLM with rubric |
| **Verification Agent** | Fact-check every link, price, opening time, and distance before output; kill or flag anything unverifiable | Link checker, live re-queries |
| **Output Composer Agent** | Assemble the final document per Section 8 spec, with reasoning attached to every decision | Templating + LLM |

**Coordination pattern:** Orchestrator → Intent → Clarification → Profile → (Routing ∥ Local Intelligence) → (Itinerary ∥ Accommodation ∥ Transport ∥ Food ∥ Experiences, with shared blackboard) → Budget reconciliation → Taste Critic loop (≤2 revision cycles) → Verification → Composer. Every inter-agent message is logged for observability and debuggability.

## 8. Output Specification

The plan is a rich, interactive document (web view + PDF export), with these sections:

### 8.1 Trip at a Glance
Route map, city sequence with nights per city, trip theme in one sentence ("A slow, food-led loop through the Marwar desert with one royal splurge"), total budget vs estimate, best-single-decision highlight.

### 8.2 Why This Plan — The Reasoning Layer
A dedicated section, and inline "Why?" expandables throughout, explaining every material decision:
- Why these cities and this sequence (and which cities were *rejected* and why — "Bikaner dropped: adds 6 h driving for interests you weighted low").
- Why these dates/timings (crowd curves, golden hours, festival alignment).
- Why each hotel beat its alternatives (with the runner-up shown).
- Why this transport mode per leg (cost/time/experience trade-off table).
- What trade-offs were made against budget and pace, explicitly.

This transparency is the product's trust engine and must never be omitted.

### 8.3 Day-by-Day Itinerary
For each day: theme; time-blocked schedule (morning/afternoon/evening with clock times); per-activity details — duration, ticket price with **booking link**, dress code, photography rules, accessibility notes; meal slots with restaurant picks (**links**, price band, signature dishes, dietary confirmation); intra-day transport with realistic durations; free-time blocks (protected, labelled as intentional); sunset/sunrise callouts; daily walking distance and fatigue score; a "if you're tired, skip X first" note.

### 8.4 Stays
Per city: the recommended property with **direct link + at least one OTA link**, live nightly rate, cancellation terms, room-type advice ("ask for a lake-facing room on floors 2–3"), 2 alternatives (one cheaper, one splurge), neighbourhood note, check-in logistics.

### 8.5 Logistics Dossier
Every intercity leg with mode, operator, class, duration, cost, **booking link**, booking-deadline warnings (train windows, Ranthambore safari zones); car-with-driver guidance (typical rates, what's included, tipping norms, verified operators); airport/station transfer plans; a consolidated **booking checklist ordered by deadline** ("Book these 3 things this week").

### 8.6 Budget Ledger
Category-wise table (stay, transport, food, activities, shopping buffer, contingency 10%) vs the user's budget; per-day burn estimate; cash-vs-card guidance; where the plan sits in the band and the top three levers to cut or upgrade.

### 8.7 Practical Companion
Packing list generated from season + activities; weather outlook; SIM/eSIM, ATMs, tipping; cultural etiquette (temple dress codes, photography consent); scam warnings specific to the route (gem scams, guide touts); safety notes (with solo-female-specific guidance when relevant); emergency numbers, hospitals per city; embassy info for internationals; visa/e-visa steps if applicable; key Hindi/Marwari phrases.

### 8.8 Contingencies
Plan-B for each fragile element: rain-day alternates, "if the train is delayed", monument-closed fallbacks, heat-wave rescheduling (indoor mornings), sick-day slack.

### 8.9 Export & Share
PDF download, calendar sync (.ics per activity), shareable read-only link, offline-friendly view, map export with all pins (Google Maps list link).

## 9. Decision Engine: How Variables Combine

The system's judgment must be encoded, not vibes:

1. **Hard constraints first** — dates, budget cap, mobility, dietary, drive-time caps, park booking windows. These prune the option space; violations are never presented.
2. **Routing feasibility** — real road-hours (not distances), one-way circuits over backtracking, ≤1 hotel change per 2 nights unless pace = packed.
3. **Taste-vector scoring** — every candidate (hotel, activity, restaurant, city) is scored against the weighted interest profile and the dials (iconic↔offbeat, luxury↔authenticity, crowd tolerance).
4. **Temporal optimisation** — crowd curves by hour, golden hours for photography, festival alignment, weekday/weekend effects, heat-aware scheduling (outdoor mornings, indoor 12–4 pm in warm months).
5. **Budget allocation** — splurge philosophy drives non-uniform allocation; the Budget Agent arbitrates conflicts between agents' picks.
6. **Diversity & narrative** — no two consecutive fort-heavy days; each day gets a theme; the trip should have an arc (build-up → peak experience → wind-down), which is what "taste" feels like to a user.
7. **Verification gate** — nothing unverified ships; degraded-confidence items are visibly flagged ("price as of 12 Jul, confirm at booking").

## 10. Delight Features (beyond the ask)

- **Trip Personality Card**: after intake, show the traveller a fun, shareable summary of their inferred taste profile ("You're a Slow-Burn Romantic with a street-food streak") — confirms understanding and is inherently viral.
- **Collaborative planning**: share a draft with co-travellers; they vote/comment on options; the planner reconciles conflicting preferences and shows the compromise reasoning.
- **Price-drop & availability watch**: watch recommended hotels/trains and email/WhatsApp when prices drop or a waitlisted train confirms.
- **Booking-deadline reminders**: scheduled nudges keyed to the checklist ("Ranthambore zone booking opens tomorrow 10 am — here's the link").
- **In-trip companion mode (Phase 2)**: live day view, WhatsApp bot for "what now?" queries, real-time replanning on delays/weather, running expense tracker against the ledger.
- **Photo-spot layer**: pinned coordinates + best time for the shots the route is famous for (blue city rooftops, Gadisar sunrise, Amer from Jaigarh).
- **Local guide & driver marketplace**: vetted, reviewed drivers/guides with direct contact — the single highest-anxiety booking for Rajasthan trips.
- **Sustainability score**: per-plan footprint and ethics notes (animal welfare choices, community-owned stays, artisan-direct shopping).
- **Memory**: returning users' preferences persist; "plan my next trip" starts warm.
- **Multi-language**: input and output in Hindi and major international languages.
- **Human concierge escalation (premium)**: hand the AI plan to a human expert for a 20-minute review call.

## 11. Production-Readiness Requirements (Non-Functional)

- **Latency & streaming**: clarifying questions in <3 s; full plan generation streamed progressively (skeleton first, sections fill in) with agent-status visibility ("Checking hotel prices in Udaipur…"); complete plan in <90 s.
- **Hallucination controls**: all entities (hotels, restaurants, monuments) must resolve to records in a curated Rajasthan knowledge base or live API results; the Verification Agent gates output; broken links are auto-retested nightly for saved plans.
- **Data freshness**: prices/availability fetched at plan time and timestamped; knowledge base (monument hours, festival dates) refreshed on a schedule with provenance tracking.
- **Cost control**: per-plan token/API budget enforced by the Orchestrator; cheap models for extraction/classification, strong models for taste-critical reasoning; aggressive caching of routing matrices and static content.
- **Evaluation**: golden-set trips with expert-rated rubrics (constraint satisfaction, taste fit, factual accuracy, reasoning quality); regression evals on every prompt/agent change; A/B on question strategies and plan formats.
- **Observability**: full agent-conversation traces, per-agent latency/cost dashboards, plan-quality telemetry (edit rate, section-level thumbs).
- **Reliability**: graceful degradation when a data source is down (flagged, not silently wrong); idempotent plan generation; save/resume drafts.
- **Security & privacy**: PII (passport, dates, party composition) encrypted at rest; no training on user data without consent; data-deletion self-service; rate limiting and abuse controls on the free prompt box.
- **Platform**: mobile-first responsive web, WCAG 2.1 AA accessibility, SEO-friendly public sample itineraries, auth with social login + guest mode (plan without account, sign up to save).

## 12. Success Metrics

- **Plan acceptance rate**: % of generated plans users save/export without major regeneration.
- **Edit depth**: median number of revision requests per plan (low = intake + taste working).
- **Clarification efficiency**: questions asked vs plan-quality gain; abandonment rate at the question step.
- **Link/booking CTR**: users clicking through to book = trust signal (and monetisation via affiliates).
- **Factual-defect rate**: verified complaints of wrong hours/prices/closures per 100 plans (target ≈ 0).
- **NPS / "felt personal" score**: post-plan one-tap survey: "Did this feel made for you?"
- **Return rate**: users planning a second trip.

## 13. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| LLM hallucination of venues/prices | Curated knowledge base + Verification Agent gate + timestamped live data |
| Over-questioning kills conversion | Sensitivity-ranked, capped clarification; "you decide" escape hatch |
| Live pricing APIs unreliable/expensive | Cache bands, show ranges with timestamps, degrade gracefully with flags |
| Multi-agent cost/latency blow-up | Orchestrator budgets, model tiering, parallelism, caching, ≤2 critic loops |
| Generic output despite rich input | Taste Critic Agent as adversarial gate; "reasoning layer" forces specificity; diversity rules in Section 9 |
| Seasonal misadvice harms trust (e.g., May desert trips) | Hard seasonal warnings surfaced during intake, not buried in output |
| Affiliate incentives corrupting recommendations | Ranking is taste/constraint-driven; monetisation never re-orders picks; disclose affiliate links |

## 14. Phasing

- **Phase 1 (MVP)**: NL intake + clarifying questions + structured panel; core agents (intent, routing, itinerary, accommodation, transport, food, budget, verification, composer); full-spec output with links; PDF/share export; classic + offbeat Rajasthan coverage.
- **Phase 2**: taste-critic refinement loops, collaborative planning, price watch, reminders, guide/driver marketplace, WhatsApp in-trip companion, memory.
- **Phase 3**: multi-region India expansion, human concierge tier, native mobile apps.

---

*This document is the source of truth for scope and intent. Every feature decision should trace back to the core promise: a plan so personal, reasoned, and complete that the traveller trusts it more than a human agent — and understands it better.*
