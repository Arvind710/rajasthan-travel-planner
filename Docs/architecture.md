# Architecture: AI-Powered Multi-Agent Travel Planner for Rajasthan

> Companion to [problemstatement1.md](problemstatement1.md). That document defines *what* we build; this one defines *how*. Every choice below traces back to four hard realities of this project:
>
> 1. **We rely entirely on data available on the public internet** — no paid data vendors, no partnerships.
> 2. **LLM budget is tiny**: Groq free tier (`llama-3.3-70b-versatile`: 30 req/min, 1K req/day, 12K tokens/min, 100K tokens/day) for the worker agents, and a **$5 OpenAI credit** reserved for the Taste Critic.
> 3. **Consumer-facing product** — the UI/UX must be world-class, not "developer default".
> 4. **Frontend and backend are fully separate** applications talking over a versioned HTTP/SSE API.

---

## 1. Governing Principles

| Principle | Consequence in the design |
|---|---|
| **Code over tokens** | Anything deterministic (filtering, scoring, routing, budget math, schedule packing) is done in plain Python against our own database. LLMs are reserved for what only LLMs can do: intent extraction, clarifying-question generation, taste reasoning, and prose composition. This is what makes the Groq free tier survivable. |
| **Data-first, LLM-second** | The system's knowledge lives in a curated **Rajasthan Knowledge Base (KB)** that we build by scraping/ingesting the internet *offline, ahead of time*. At plan time, agents *query* the KB; they never ask the LLM for facts. This kills hallucination at the root (Section 11 of the problem statement). |
| **The schema is the contract** | The Section-5 traveller variable model is encoded once as Pydantic models, exported as JSON Schema + generated TypeScript types. Frontend forms, agent I/O, and the database all speak this one schema. |
| **Everything timestamped, everything provenance-tracked** | Every fact in the KB carries `source_url`, `fetched_at`, and `confidence`. The Verification Agent and the UI's "price as of…" flags fall straight out of this. |
| **Graceful degradation** | Every external dependency (a scraper target, an API, even Groq itself) has a defined failure mode: serve cached data with a staleness flag, or visibly omit — never silently invent. |

---

## 2. System Overview

```mermaid
flowchart TB
    subgraph Frontend ["FRONTEND — Next.js (Vercel)"]
        UI[Chat intake + detail panel]
        PLAN[Streaming plan document]
        MAP[Route map / PDF export]
    end

    subgraph Backend ["BACKEND — FastAPI (single service)"]
        API[REST + SSE API layer]
        ORCH[Orchestrator<br/>state machine + token budgeter]
        subgraph Agents
            A1[Intent / Clarification / Profile]
            A2[Routing · Itinerary · Stays ·<br/>Transport · Food · Experiences · Budget]
            A3[Taste Critic — OpenAI]
            A4[Verification · Composer]
        end
        DAL[Data Access Layer<br/>typed queries, hybrid retrieval]
    end

    subgraph Data ["DATA PLATFORM"]
        PG[(PostgreSQL + pgvector<br/>canonical KB)]
        RAW[(Raw scrape store<br/>compressed JSON on disk/S3)]
        PIPE[Ingestion pipeline<br/>scrapers → normalize → resolve → load]
        LIVE[Live-check workers<br/>link/price re-verification at plan time]
    end

    INTERNET[(Public internet:<br/>official sites, OTAs, blogs,<br/>Reddit, Wikipedia, APIs)]

    UI -->|HTTPS JSON| API
    API -->|SSE stream| PLAN
    ORCH --> Agents
    Agents --> DAL
    DAL --> PG
    PIPE --> RAW --> PG
    INTERNET --> PIPE
    A4 --> LIVE --> INTERNET
```

Three planes, deliberately decoupled:

1. **Data plane** (offline, scheduled): scrapes and ingests the internet into the KB. Runs nightly/weekly; has no latency constraints, so it can be slow, polite, and thorough.
2. **Planning plane** (online, per-request): the orchestrator + agents. Reads the KB, calls LLMs sparingly, streams output. Only the Verification Agent touches the live internet at plan time, and only for cheap checks (HTTP status, price re-fetch on a handful of URLs).
3. **Presentation plane**: the Next.js frontend, a pure consumer of the API.

---

## 3. Data Strategy

This is the heart of the system. The product's promise — "verified, linked, current, taste-aware" — is a data problem before it is an AI problem.

### 3.1 What we collect — the Rajasthan Knowledge Taxonomy

The KB must answer *any* travel query a user can type — "plan a bike loop from Udaipur", "I want royal vibes but real ones, not a themed hotel", "haunted places near Jaipur", "where was Octopussy filmed", "best ghevar in the old city", "leopards without the Ranthambore crowds" — not merely fill itinerary slots. So we model **sixteen knowledge domains**, not just bookable inventory. Every record in every domain shares one **entity envelope** — `id, name, geo, city/region link, description, taste_tags[], embedding, media[], source_url, fetched_at, confidence` — so hybrid retrieval (§3.5) works uniformly across all of it, and a query like "aesthetic sunset spots with royal vibes" pulls from viewpoints, stays, and experiences in a single pass.

**D1 · Geography & sub-regional identity.** Rajasthan is seven-plus distinct cultural regions, not one destination: **Marwar** (Jodhpur's desert austerity), **Mewar** (Udaipur's lake-and-hill romance), **Shekhawati** (open-air fresco-haveli galleries), **Hadoti** (Bundi/Kota river-and-canyon country), **Dhundhar** (Jaipur), **Godwar/Jawai** (leopard granite hills), **Vagad** (tribal south), the Braj-tinged east (Bharatpur/Alwar). *Collect:* region identity cards — landscape, vibe, signature experiences, how regions contrast (a great trip's narrative arc crosses regions; this is what powers "depth vs breadth" reasoning). *Sources:* Wikivoyage, Wikipedia, imperial gazetteers on archive.org, RTDC.

**D2 · History & dynasties.** Rulers and timelines per city (Sisodias of Mewar, Rathores of Marwar, Kachwahas of Amber, Bhatis of Jaisalmer), the events that make sites mean something — the three sieges and jauhars of Chittorgarh, Haldighati, Sawai Jai Singh II building Jantar Mantar and planned Jaipur, Umaid Bhawan as a famine-relief project. *Collect:* per-monument "story capsules" (200-word narratives + dates + characters) linked to attractions, so the Composer can narrate like a great guide instead of listing facts. *Sources:* Wikipedia/Wikidata, James Tod's *Annals and Antiquities of Rajasthan* and district gazetteers (public domain — archive.org/Project Gutenberg), Sahapedia, ASI publications.

**D3 · Stories, legends & folklore.** The layer that makes Rajasthan feel enchanted: the Bhangarh curse, Kuldhara's overnight abandonment, Rani Padmini, Panna Dhai's sacrifice, Meera Bai, the Dhola-Maru romance, folk deities with living pilgrimages (Pabuji, Tejaji, Gogaji, Ramdevji), Karni Mata's holy rats, the "cursed" Kiradu temples. *Collect:* retold story text (attributed, never plagiarised verbatim), the entity it attaches to, and a "tell this when" hook (e.g., Kuldhara story → en route Jaisalmer→Sam). *Sources:* Sahapedia, Atlas Obscura, public-domain folklore collections (archive.org), regional blogs, YouTube storytelling channels.

**D4 · Living culture & performing arts.** Kalbeliya dance and Jaipur's city listing (UNESCO), Ghoomar, Manganiyar & Langa musician communities (Jaisalmer/Barmer), kathputli puppetry, Phad scroll-painting storytellers, turban (safa) styles by region, dialects (Marwari/Mewari/Dhundhari/Hadoti), etiquette around village customs (observe the Bishnoi opium ceremony; never partake). *Collect:* what each tradition is, **where to experience it authentically** (Dharohar at Bagore-ki-Haveli, Mehrangarh's sunset concerts and World Sacred Spirit Festival, artist villages) vs the staged version (Chokhi Dhani — fun, but tagged as such). *Sources:* UNESCO ICH lists, Sahapedia, Jaipur Virasat Foundation, festival programmes, Mehrangarh Museum Trust.

**D5 · Cuisine & food culture.** A dish canon per region — dal baati churma, laal/safed maas, ker sangri, gatte ki sabzi, Jodhpur's mawa kachori and mirchi vada, Pushkar malpua, Bikaneri bhujia, Teej-season ghevar, Hadoti's kachoris — mapped to **legendary specific places** (LMB and Rawat kachori in Jaipur, Janta Sweet Home in Jodhpur, doodh-jalebi breakfasts), plus thali institutions, food-walk routes, cooking classes, and street-food-safety grading. Dietary mapping (Jain-reliable kitchens, vegan-possible) is first-class data, not a filter afterthought. *Sources:* Zomato, Google reviews, food bloggers/vloggers (YouTube transcripts), regional cookbooks, local news "best of" lists.

**D6 · Fairs & festivals (full annual calendar).** Beyond the famous five: Pushkar Camel Fair, Jaisalmer Desert Festival, Teej and Gangaur (Jaipur processions), Marwar Festival, Makar Sankranti kite skies (14 Jan), Elephant Festival, Ajmer Urs, Baneshwar tribal fair, Kolayat and Ramdevra fairs, Karni Mata fairs, Bundi Utsav, Kumbhalgarh Festival, Shekhawati Festival, Braj Holi (Bharatpur), Mount Abu Summer Festival, **Jaipur Literature Festival** (Jan), **Magnetic Fields** at Alsisar (Dec), World Sacred Spirit Festival, Udaipur World Music Festival. *Collect:* fixed vs lunar dates (resolved per year via Drik Panchang), what-it-actually-feels-like notes, crowd/price impact (hotel prices triple at Pushkar Mela), ticket/pass links. *Sources:* RTDC calendar, Drik Panchang, official festival sites, BookMyShow/insider.in, district sites, news.

**D7 · Monuments & attractions (typed sub-catalogues).** Deepen the flat "attractions" list into typologies, each with its own fields: **stepwells** (Chand Baori Abhaneri, Panna Meena ka Kund, Toorji ka Jhalra, Raniji ki Baori), **cenotaph gardens** (Bada Bagh, Jaswant Thada), **temple clusters** (Ranakpur, Dilwara, Osian, Eklingji, Nathdwara, Khatu Shyamji, Karni Mata, Mehandipur Balaji, border-post Tanot Mata), **forts beyond the big five** (Kumbhalgarh's 36-km wall, Chittorgarh, Gagron water-fort, Taragarh Bundi, Junagarh, Bala Quila), **haveli towns** (Patwon/Nathmal/Salim Singh in Jaisalmer; Mandawa, Nawalgarh, Fatehpur, Ramgarh in Shekhawati), and **night experiences** (Amber light-and-sound, Mehrangarh after dark, City Palace by night). *Sources:* Tier-1/2 as before, plus INTACH listings and Atlas Obscura.

**D8 · Viewpoints, photo spots & aesthetics.** Named vantage points as first-class entities with coordinates, subject, best time and season: the blue city from Mehrangarh's ramparts and Pachetia Hill, Amber from Jaigarh, Gadisar Lake sunrise, Vyas Chhatri sunset (Jaisalmer), Monsoon Palace and Ambrai Ghat (Udaipur), Chand Baori's geometry, the surreal **Kishangarh marble-slurry "moonscape"**, Sambhar salt flats, Khichan's demoiselle-crane feedings (Nov–Feb mornings), Garadia Mahadev over the Chambal canyon, Menal falls in monsoon, named rooftop cafés with fort views. Include drone rules (banned near forts and the border belt) and monument camera fees. *Sources:* photography blogs, YouTube vlogs, Flickr/500px geotags, Google Maps photo-density signals, manually curated Instagram location pages, Atlas Obscura.

**D9 · Activities, adventure & experiences (expanded).** **Desert:** camel vs jeep safari, Sam vs quieter Khuri, camp tiers, dune dinners, paramotoring/quad rides. **Aerial:** hot-air ballooning (Jaipur, Pushkar). **Adventure:** Flying Fox zip-lines (Mehrangarh, Neemrana), Aravalli treks (Mount Abu trails), cycling tours (Jaipur old city dawn rides, rural Udaipur), **Chambal river safaris among gharials**, horse safaris on Marwari horses, vintage-car museum drives. **Wellness:** ayurveda, palace spas, yoga retreats. **Immersive:** block-printing workshops in Bagru, blue-pottery and miniature-painting classes, puppet-making, Bishnoi village safaris, farm homestay days, heritage and food walks per city. Every activity carries **ethics tags** (Amber elephant rides → jeep alternative; camel-welfare-certified operators only). *Sources:* Viator/GetYourGuide/Klook structured listings (prices, durations, review counts), Airbnb Experiences, TripAdvisor Things-to-Do, operator sites, World Animal Protection guidance.

**D10 · Wildlife & nature.** Ranthambore **with zone-level intelligence** (zone 1–10 sighting odds, gate logistics, 90-day booking windows, Jul–Sep core closure), Sariska, **Jawai/Bera leopard country** (community conservancies — the luxury-offbeat sweet spot), Keoladeo/Bharatpur (UNESCO wetland, Nov–Feb), Tal Chhapar blackbucks, Desert National Park (Great Indian Bustard), Khichan cranes, National Chambal gharial sanctuary, Kumbhalgarh sanctuary (wolves), Sambhar flamingos. *Collect:* species-by-season matrices, safari booking mechanics, lodge ecosystems around each park. *Sources:* `fmdss.forest.rajasthan.gov.in`, park sites, **eBird API** (free; hotspot + seasonality data), safari-operator blogs, WII reports.

**D11 · Stays — the full spectrum, royal and exotic tiers included.** A stay-tier taxonomy: hostel (Zostel, Moustache) → homestay/guesthouse → boutique haveli (RAAS Jodhpur) → **heritage owner-hosted** (Rohet Garh, Deogarh Mahal, Castle Kanota, Bhainsrorgarh Fort — often the erstwhile family still hosting dinner) → grand palace (Taj Lake Palace, Rambagh, Umaid Bhawan — with the royal family in residence) → ultra (Aman-i-Khás, Suján Sher Bagh/Jawai/The Serai, Six Senses Fort Barwara, Alila Fort Bishangarh — a converted warrior fort) → desert camps (luxury vs basic) → eco/rural gems (Lakshman Sagar, Chhatra Sagar's tents on a 19th-century dam) → quirky (treehouses, stepwell-view rooms). Plus a **royal-experiences catalogue** beyond rooms: private dinner at Jag Mandir, high tea at Rambagh's veranda, vintage-car transfers, polo season in Jaipur (Dec–Mar), dining with heritage-property families. *Sources:* **IHHA (Indian Heritage Hotels Association) directory** — the royal-stay backbone, Relais & Châteaux/SLH lists, brand sites, OTA scrapes, Condé Nast Traveller / T+L editorial lists.

**D12 · Transportation intelligence — the mode-selection brain.** Two layers:

*Corridor facts* — for every city-pair: real road hours **and road quality/safety rating**, train options with class advice (the Jodhpur–Jaisalmer overnighter arriving to desert dawn is an *experience*, not just transit; Jaipur–Delhi double-decker/Vande Bharat), seasonal flights (Jaisalmer's winter-only routes), bus quality, and **scenic-route catalogues with stops** (Jodhpur→Jaisalmer via Osian and Khichan; Udaipur→Jodhpur via Ranakpur and Jawai; Jaipur→Agra via Abhaneri and Bharatpur; Kota–Bundi Chambal country).

*Mode-selection rules* — encoded, deterministic, profile-aware (§9 of the problem statement). Illustrative rows of the matrix the Transport Agent runs on:

| Context | Recommended mode | Encoded reasoning |
|---|---|---|
| Udaipur → Ranakpur → Kumbhalgarh loop, Oct–Mar, confident rider, no kids | **Rented Royal Enfield / scooter** | Aravalli curves, light traffic, stops every 30 min — the ride *is* the experience |
| Jodhpur → Jaisalmer, any profile | Car+driver via Osian/Khichan, or overnight train | ~5 h desert highway; detours beat point-to-point; train = dawn-in-the-dunes arrival |
| Jaipur ↔ Delhi | Train over car | NH48 traffic makes rail faster and calmer |
| Udaipur → Jaisalmer direct | Break the journey (Jodhpur or Jawai) | ~10 h drive violates most drive-tolerance caps |
| Any desert leg, May–June | AC car only, depart before 10 am; **veto bike** | 45 °C+ makes two-wheelers a safety issue |
| Luxury profile, 7+ days | Offer Palace on Wheels as an alternative architecture | The train replaces hotels + transport entirely |

*Collect also:* bike/scooter rental markets per city (Royal Brothers, OnnBikes, local Jaisalmer shops), self-drive cars (Zoomcar/Revv), car-with-driver day-rate cards (~₹2.5–4k/day sedan + per-km norms, tipping), and per-city local transit: **Jaipur has a metro**, Ola/Uber solid in Jaipur/Udaipur/Jodhpur but thin in Jaisalmer/Bundi (auto negotiation norms needed), e-rickshaw old-city coverage, RTDC hop-on tours. *Sources:* OSRM + Google routes, erail/NTES, RSRTC, rental platforms, road-trip blogs and YouTube ride vlogs, Reddit (r/india, r/indianbikes) for road-condition ground truth.

**D13 · Shopping, markets & craft provenance.** Market-by-market maps with *what each is actually for*: Jaipur's Johari (jewellery), Bapu (textiles/mojris), Tripolia (lac bangles); Jodhpur's Sadar Market around the clock tower; Udaipur's Hathi Pol (miniatures); Jaisalmer fort's embroidery lanes; Pushkar's boho bazaar; Kota Doria at source; Shekhawati antiques. **GI-registry-backed authenticity data** (Bagru & Sanganer prints, blue pottery, Kota Doria, Thewa of Pratapgarh, Molela terracotta) + artisan-direct and cooperative addresses (fair price, real provenance), bargaining norms, and a **scam-pattern library** (the Jaipur gem-investment scam, "export-quality" carpet ploys) mined from Reddit and consular advisories. *Sources:* GI registry (ipindia.gov.in), craft-council/Dastkari Haat directories, Google Maps, blogs, Reddit scam threads.

**D14 · Pop culture, film locations & destination weddings.** Octopussy's Lake Palace and Monsoon Palace (Udaipur rooftop restaurants still screen it nightly — a ready-made evening slot), The Dark Knight Rises at Mehrangarh, The Best Exotic Marigold Hotel at Ravla Khempur, Jodhaa Akbar at Amber, Paheli's Rajasthan. Celebrity-wedding venues (Umaid Bhawan, Suryagarh, Taj Lake Palace) as a "royal vibes" query class, JLF as cultural pilgrimage. *Sources:* IMDb filming-locations, film-tourism blogs, news archives, venue sites.

**D15 · Offbeat, dark & border tourism.** Bhangarh — legally closed after sunset, which is itself the story; Kuldhara ghost village; Kiradu's "cursed" temples near Barmer; abandoned Shekhawati havelis; **Longewala war memorial + Tanot Mata temple** (1971 war lore; border-area permit rules); Sambhar's abandoned rail spurs and salt works; tribal Vagad and the Baneshwar fair. *Collect:* access rules and permits alongside the stories — offbeat sites are where practical data is scarcest and hallucination risk highest. *Sources:* Atlas Obscura, army/war-memorial tourism pages, district sites, blogs, YouTube.

**D16 · Practical & safety intel.** As before (hospitals per city, emergency numbers, SIM/eSIM, ATMs, tipping, visa steps, phrases) plus: per-city **solo-female safety notes** mined from Reddit/blog first-person accounts, monument dress codes, festival-time road closures, and heat-protocol guidance (the 12–4 pm indoor rule, Apr–Jun).

**Coverage is tested, not assumed.** We maintain `evals/query_bank.yaml` — 150+ real query archetypes spanning all sixteen domains ("bike trip from Udaipur", "most haunted fort", "authentic Kalbeliya, not a dinner show", "best sunset in Jaisalmer", "where do royals actually stay"). CI asserts each resolves to ≥3 KB entities with live sources; unresolved queries become the backlog that drives the next ingestion sprint. This is the mechanism that keeps "we can handle any travel query" true over time.

#### Core operational entities (the bookable / schedulable layer)

| Entity | Key fields | Powers which agent |
|---|---|---|
| **City / Region** | description, vibe tags, ideal nights, seasonality notes, safety notes, airports/stations | Routing |
| **Attraction / Monument** | opening days & hours, ticket prices (Indian/foreigner/camera), closed days, visit duration, best time-of-day (crowd curve, golden hour), accessibility (stairs, wheelchair), booking link, dress code, photography rules, taste tags | Itinerary, Experiences |
| **Hotel / Stay** | property character (haveli/palace/hostel/camp…), price band, location + view tags, amenities (pool, lift, AC), review score + review-text digest, direct link + ≥1 OTA link, cancellation norms | Accommodation |
| **Restaurant / Food stop** | cuisine, dietary coverage (veg/Jain/vegan/halal), price band, signature dishes, hygiene signal, hours, link | Food & Dining |
| **Experience / Activity** | type (safari, craft workshop, balloon, walk, show), operator, price, duration, ethics tags (animal welfare), booking link, booking-window rules (e.g., Ranthambore zones open ~90 days out) | Experiences |
| **Transport leg** | city-pair road hours (real, not straight-line), train numbers/classes/durations, flight routes, typical car-with-driver rates, booking links/windows | Transport, Routing |
| **Event / Festival** | dates per year, location, crowd/price impact, taste tags | Local Intelligence |
| **Weather climatology** | monthly normals per city (temp, rain), sunrise/sunset | Itinerary, Local Intelligence |
| **Practical intel** | scam patterns per city, hospitals, emergency numbers, tipping norms, SIM/visa guidance, phrases | Composer (Practical Companion) |

**Scale estimate (post-taxonomy):** ~25 destinations + ~40 satellite villages/sites, ~450 attractions across the typed sub-catalogues, ~1,500–2,500 stays across all tiers, ~800 food entities, ~400 experiences/activities, ~60 fairs & festivals, ~150 viewpoints/photo spots, ~60 scenic corridors + mode rules, ~300 story/history/culture capsules, ~120 markets & craft records, ~30 film locations, ~15 wildlife parks with zone data. Still *small data* — well under 100K rows. That's a huge strategic advantage: we can afford human/LLM curation passes over the whole KB, and it fits in a free-tier Postgres.

### 3.2 Where the data comes from (source map)

Ordered by trust; when sources conflict, higher tier wins and the conflict is logged for review.

**Tier 1 — Structured, free, API-accessible (use first, always):**

| Source | Data | Access |
|---|---|---|
| **Wikidata / Wikipedia** | Monument facts, coordinates, history, images (licensing-clean) | Public API |
| **Wikivoyage** | City overviews, get-in/get-around, safety, editorial in CC license | Public API/dumps |
| **OpenStreetMap (Overpass API)** | POI coordinates, hotel/restaurant existence, geometry | Free API |
| **OSRM (self-hosted or public)** | Real road-hours matrix between all city pairs | Free; precompute once, cache forever |
| **Open-Meteo** | Weather forecasts + historical climatology | Free, no key |
| **sunrise-sunset.org / astral (lib)** | Golden-hour times per city per date | Free |
| **Reddit JSON API** | r/india, r/IncredibleIndia, r/solotravel, r/backpacking threads on Rajasthan: authentic recent experiences, scam reports, hidden gems | Free JSON endpoints (append `.json`), OAuth for volume |
| **data.gov.in** | Tourism statistics, monument lists | Free API |
| **Sahapedia** | Deep, citable essays on Rajasthani music, crafts, temple architecture, folklore (D2–D4) | Open web, attribution |
| **archive.org / Project Gutenberg** | Public-domain history & folklore: Tod's *Annals and Antiquities of Rajasthan*, imperial district gazetteers — the storytelling substrate (D2, D3) | Free downloads |
| **UNESCO ICH & World Heritage lists** | Kalbeliya, kathputli context, Jaipur city + hill-forts listings (D4, D7) | Public |
| **eBird API** | Birding hotspots + species seasonality for Keoladeo, Tal Chhapar, Khichan (D10) | Free API key |
| **GI Registry (ipindia.gov.in)** | Ground truth for authentic crafts: Bagru/Sanganer prints, blue pottery, Kota Doria, Thewa (D13) | Public |
| **Drik Panchang** | Hindu-calendar resolution of movable festival dates per year (D6) | Public pages |

**Tier 2 — Official websites (scrape politely; ground truth for hours/prices/dates):**

| Source | Data |
|---|---|
| `tourism.rajasthan.gov.in` (RTDC) | Official attraction lists, festival calendar, RTDC hotels |
| ASI / `asi.nic.in` + monument ticketing portals | Ticket prices (Indian/foreigner), open days, online booking links |
| `fmdss.forest.rajasthan.gov.in` | **Ranthambore/Sariska safari booking**: zones, windows, prices — the hard scheduling constraint users don't know |
| Indian Railways (`erail.in`, `indianrailinfo`, NTES) | Train numbers, schedules, classes, typical availability |
| RSRTC (`rsrtconline.rajasthan.gov.in`) | Intercity bus routes/fares |
| Airport/airline sites (Jaipur JAI, Udaipur UDR, Jodhpur JDH, Jaisalmer JSA) | Route existence and seasonality |
| District administration sites | Local advisories, event announcements |
| **IHHA — Indian Heritage Hotels Association directory** | The authoritative list of genuine heritage/royal properties (D11) |
| Monument trust sites (Mehrangarh Museum Trust, City Palace Jaipur/Udaipur, Amber) | Night visits, museum tickets, concert/festival calendars (D4, D7) |
| Official festival sites (JLF, Magnetic Fields, World Sacred Spirit) | Dates, line-ups, pass prices (D6) |

**Tier 3 — Commercial platforms (scrape carefully — see legal notes 3.6):**

| Source | Data | Notes |
|---|---|---|
| **Google Maps / Places API** | Ratings, review counts, hours, price level, photos | $200/mo free credit ≈ thousands of Place Details calls — effectively free at our scale; **prefer the API over scraping Google** |
| **Booking.com / Agoda / MakeMyTrip / Goibibo** | Hotel inventory, price bands, review scores, cancellation terms | Scrape for *price bands + links*, not live availability; deep-link out for booking (also the affiliate monetisation path) |
| **TripAdvisor** | Attraction/restaurant rankings, review text for taste-tag mining | Aggressive anti-bot; scrape slowly or rely on Google reviews instead |
| **Zomato / Swiggy Dineout** | Restaurant menus, dietary info, price-for-two | Zomato pages are scrapeable at low volume |
| **Hostelworld** | Hostel data for the backpacker persona | |
| **Airbnb** | Homestay character data | Hard to scrape; low priority |
| **Viator / GetYourGuide / Klook** | Structured activity listings: prices, durations, inclusions, review counts (D9) | Affiliate APIs exist — prefer them over scraping |
| **BookMyShow / insider.in** | Ticketed shows, events, festival passes (D6) | Low-volume scrape |
| **Royal Brothers / OnnBikes / Zoomcar / Revv** | Bike & self-drive rental availability and rates per city (D12) | Low-volume scrape |

**Tier 4 — Editorial & social (the "taste" corpus):**

| Source | Data |
|---|---|
| Travel blogs (search-discovered: "Bundi itinerary", "Jaisalmer offbeat", etc.) | Opinionated, current, ground-level detail — the raw material for taste tags and "why" reasoning |
| YouTube (transcripts via `youtube-transcript-api`) | Vlogs contain honest hotel/food reviews and logistics reality (road conditions, scams) |
| Instagram location pages | Photo-spot coordinates, current aesthetics — **hardest to scrape; treat as manual/curated input, low priority** |
| Google News / RSS | Strikes, closures, weather events → Local Intelligence Agent |
| **Atlas Obscura** | Offbeat/dark-tourism gold: Bhangarh, Kuldhara, Kiradu, the Kishangarh marble moonscape (D8, D15) |
| **IMDb filming locations + film-tourism blogs** | The Octopussy / Dark Knight Rises / Marigold Hotel location layer (D14) |
| **Condé Nast Traveller / Travel+Leisure / editorial "best of" lists** | Luxury and royal-experience tier signals; splurge-worthiness ranking (D11) |
| Official festival calendars + Drik Panchang | Hindu-calendar festival dates per year (Teej, Gangaur, Diwali shift annually) |

**Sources the brief missed (now added):** the public-domain history corpus on archive.org/Gutenberg (Tod's *Annals*, district gazetteers — free, rich, legally clean storytelling material), Sahapedia and UNESCO ICH for culture, the GI registry for craft authenticity, the IHHA directory for genuine royal/heritage stays, Atlas Obscura for offbeat/dark tourism, eBird for wildlife seasonality, IMDb for film locations, Viator/GetYourGuide for structured activity pricing, Drik Panchang for movable festival dates, bike/self-drive rental platforms for D12, monument trust sites for night events, the Rajasthan forest-department portal for safari booking windows, YouTube transcripts as a review corpus, Reddit as the single best scam/safety/road-condition signal, and OSM/OSRM for the road-hours matrix (never trust straight-line distance in Rajasthan).

### 3.3 How we collect it (ingestion pipeline)

```
discover → fetch → store raw → parse → normalize → resolve entities → enrich → load KB → embed
```

- **Framework:** Python. `httpx` + `BeautifulSoup/selectolax` for static pages; **Playwright** for JS-heavy targets (OTAs); `scrapy` optional if a target needs crawling depth. One scraper module per source, all implementing a common `Source` interface (`discover()`, `fetch()`, `parse() → list[RawRecord]`).
- **Politeness by default:** respect `robots.txt`, 1 req / 2–5 s per domain, identifying User-Agent, exponential backoff, nightly schedule (data plane has no latency pressure).
- **Raw-first storage:** every fetched page/API response is saved verbatim (compressed JSON + HTML) *before* parsing, keyed by `(source, url, fetched_at)`. Parsers can be re-run forever without re-hitting the internet; this is the cheapest insurance in the whole system.
- **Entity resolution:** the same hotel appears on Booking, MMT, Google, and a blog. Dedup key = normalized name + geohash proximity + fuzzy match (`rapidfuzz`); merged record keeps per-source fields with provenance. Conflicts (two different prices for the same ticket) resolve by tier, then recency.
- **LLM-assisted enrichment (offline, cheap):** blog posts, Reddit threads, and review text are distilled — *by the Groq model, run offline where the rate limit doesn't hurt UX* — into structured taste tags (`romantic`, `crowded-by-10am`, `great-for-photos`, `jain-food-reliable`), one-line "local intel" notes, and pros/cons. Each distilled claim keeps a pointer to its source text.
- **Refresh cadence:** road matrix & monument descriptions — quarterly; monument hours/prices — monthly; hotel price bands & review scores — weekly; events/advisories — daily; live link/price checks — at plan time + nightly for saved plans.
- **Scheduling:** `APScheduler` inside a small worker process (upgrade path: Celery + Redis when needed). Every run writes an ingestion log row (source, records added/updated, failures) — this feeds the observability dashboard.

### 3.4 How we store it

**One PostgreSQL database with the `pgvector` extension.** (Dev fallback: SQLite + `sqlite-vec` behind the same repository interface, but Postgres from day one is recommended — free tiers on Neon/Supabase/Railway are ample for this data size.)

- **Canonical tables — one (or more) per taxonomy domain:** `regions`, `cities`, `attractions` (+ typed sub-catalogue fields), `stays`, `royal_experiences`, `restaurants`, `dishes`, `experiences`, `wildlife_parks` (+ zone data), `transport_legs`, `road_matrix`, `scenic_routes`, `mode_rules`, `rentals`, `events`, `stories` (history/legend/folklore capsules, FK to any entity), `culture_elements`, `viewpoints`, `markets`, `film_locations`, `offbeat_sites`, `climate_monthly`, `practical_intel`, `scam_patterns` — every row carrying the shared envelope: `source_url`, `fetched_at`, `confidence`, `verified_at`, `taste_tags`, `embedding`.
- **`taste_tags`** join table: weighted tags per entity, mined from the editorial corpus — this is what the taste-vector scoring engine (problem statement §9.3) runs against.
- **`embeddings`**: pgvector columns on the descriptive text of every entity + on distilled review digests. Embeddings via a **local sentence-transformers model** (`bge-small-en-v1.5` — free, fast on CPU, zero API cost).
- **Raw store:** compressed files on disk (`data/raw/{source}/{date}/`), S3/R2 when deployed.
- **App tables (same DB):** `users`, `trips`, `traveller_profiles` (the Section-5 schema as JSONB, each field annotated `explicit|inferred|unknown` + confidence), `plans` (versioned JSON documents), `agent_traces`, `llm_calls` (tokens, latency, cost — the observability spine), `verification_results`.
- **Caching:** Postgres tables with TTL semantics for computed artifacts (routing candidates per constraint-hash, rendered plan sections). Redis only when concurrency demands it — don't add infra before it earns its place.

### 3.5 How the system talks to it (Data Access Layer)

Agents never write SQL and never scrape at plan time. A single **DAL** module exposes typed, tested query functions:

```python
dal.stays.search(city, character=[Haveli, Palace], budget_band, must_have=[Pool], view=LakeView) -> list[Stay]
dal.attractions.open_on(city, date) -> list[Attraction]          # closed-day logic lives HERE, not in prompts
dal.routing.road_hours(city_a, city_b) -> RoadLeg
dal.taste.rank(candidates, taste_vector, dials) -> list[Scored]  # deterministic scoring, no LLM
dal.retrieve.similar(text_query, entity_type, k) -> list[Hit]    # hybrid: SQL filter + pgvector + tag boost
dal.transport.recommend_mode(leg, profile, month) -> ModeAdvice  # runs the D12 matrix: bike vs car vs train vs flight
dal.stories.attached_to(entity_id) -> list[Story]                # legends/history capsules for the Composer's narration
dal.discover.query("royal vibes sunset", domains=[Viewpoints, Stays, Experiences]) -> list[Hit]  # cross-domain taste search
```

Retrieval is **hybrid**: hard SQL filters first (budget, dietary, accessibility — problem statement §9.1 "hard constraints prune, never rank"), then vector + taste-tag scoring on the survivors. The LLM receives *only the top-k pre-scored candidates as compact JSON* — this is both the hallucination guard and the token-budget guard.

The only live internet access at plan time is the **Verification Agent's** check pool: parallel `HEAD`/`GET` on every outgoing link, price re-scrape on the top hotel picks only (Playwright, bounded to ~10 pages/plan), each result timestamped into `verification_results`.

### 3.6 Legality & ethics of the scraping strategy

- Prefer APIs and openly-licensed sources (Tier 1) wherever they can answer the question; scraping is the fallback, not the default.
- Respect `robots.txt` and rate limits; never bypass auth walls, CAPTCHAs, or paywalls; cache aggressively so each target is hit as rarely as possible.
- OTA terms generally prohibit scraping — mitigate by (a) scraping only public price *bands* at low volume, (b) always deep-linking users back to the platform (we send them traffic; affiliate programs formalize this later), (c) never republishing review text verbatim — only distilled, attributed signals.
- Store attributions; the UI links to sources ("rating via Google, 4.6★ · price via Booking.com, as of 12 Jul").

---

## 4. Backend Architecture

### 4.1 Stack

| Concern | Choice | Why |
|---|---|---|
| Language/framework | **Python 3.12 + FastAPI** | Best ecosystem for scraping + LLM + Pydantic; async-native for SSE and parallel verification |
| Validation/contract | **Pydantic v2** everywhere; JSON Schema exported → TS types for the frontend (`datamodel-code-generator` / `openapi-typescript`) | One schema, two codebases, zero drift |
| Orchestration | **Hand-rolled state machine** (~300 lines), *not* LangChain/CrewAI | With a 12K TPM budget, we need exact control over every token and call; frameworks add prompt overhead and obscure failures. LangGraph is the escape hatch if graph complexity ever justifies it. |
| DB | PostgreSQL + pgvector, SQLAlchemy 2 + Alembic migrations | §3.4 |
| Jobs | APScheduler worker | §3.3 |
| Deployment | Single Docker Compose: `api`, `worker`, `postgres`. Deploy on Railway/Fly.io/a VPS | One service until scale demands more — a modular monolith, *not* microservices |

### 4.2 The Orchestrator

An explicit, resumable state machine over a shared, typed **Blackboard** (one Pydantic object holding profile, candidates, draft plan, ledger, critic notes). States:

```
INTAKE → CLARIFY (≤2 rounds) → PROFILE_FREEZE
      → ROUTE_SEARCH → [ITINERARY | STAYS | TRANSPORT | FOOD | EXPERIENCES]  (KB-parallel, LLM-serial)
      → BUDGET_RECONCILE → CRITIC_LOOP (≤2) → VERIFY → COMPOSE → DONE
```

Responsibilities beyond sequencing:

- **Token budgeter:** a token-bucket rate limiter wrapping the Groq client (28 req/min, 11K TPM soft caps — just under the real limits). Every agent declares a max token allowance; the orchestrator queues/schedules LLM calls so a plan generation *cannot* blow the per-minute limit mid-stream. All calls logged to `llm_calls`.
- **Failure policy per state:** e.g., Groq 429 → queue and stream a status update ("still thinking…"); Groq down → retry with backoff, then degrade (skip critic loop, flag plan as "unreviewed"); verification timeout → ship with "unverified" flags, never block >15 s.
- **Event emission:** every state transition emits an SSE event (`agent_status`, `section_ready`, `question`, `plan_delta`) — this directly powers the "agents working" UI.
- **Idempotency & resume:** blackboard checkpointed to `plans` after each state; a crashed generation resumes, and revision requests (§6.4 of the problem statement) re-enter the machine at the narrowest affected state with the diff computed against the previous version.

### 4.3 Agent roster → LLM usage mapping

The critical design move: **most "agents" are deterministic code with an optional small LLM step**, not chat loops.

| Agent | Deterministic core (no LLM) | LLM step (model, ~tokens/call) |
|---|---|---|
| Intent Extraction | Schema validation, date parsing | Groq: NL → Section-5 JSON, 1 call, ~1.5K |
| Clarification | Sensitivity ranking of unknown fields (static weights) | Groq: phrase top-N questions, 1 call, ~800 |
| Traveller Profile | Merge logic, taste-vector computation | — (pure code) |
| Destination & Routing | Circuit enumeration over road matrix, constraint pruning, scoring | Groq: pick + justify among top 3 circuits, 1 call, ~1.2K |
| Itinerary | Greedy/heuristic schedule packing (opening hours, pace, heat windows, golden hours, diversity rules from §9) | Groq: day themes + rationale prose, 1 call per 2–3 days, ~1.5K each |
| Accommodation | DAL search + taste ranking | Groq: "why this beat the runner-up" per city, batched, ~1K |
| Transport | Leg assembly from KB, buffer rules | Groq: mode trade-off prose, 1 call, ~800 |
| Food & Dining | Dietary hard-filter + taste ranking | Groq: curation notes, batched per city, ~1K |
| Experiences | Taste-vector match + ethics filter | folded into itinerary calls |
| Local Intelligence | Event/weather lookup for the window | — (pure code) |
| Budget | Ledger math, allocation solver, trade-off detection | Groq: phrase the trade-offs, 1 call, ~600 |
| **Taste Critic** | Rubric scaffolding | **OpenAI `gpt-4o-mini`**: score the full draft against the profile + rubric, demand revisions; 1–2 calls, ~6K each |
| Verification | Link checker, price re-fetch, hours cross-check | — (pure code) |
| Output Composer | Template assembly, section ordering | Groq: final narrative polish per section, ~4–6 calls, ~1.5K each |

**Per-plan LLM budget: ≈ 20–28 Groq calls, ≈ 35–50K Groq tokens, 1–2 OpenAI calls.**

### 4.4 LLM strategy under the real constraints

**Groq free tier math** (`llama-3.3-70b-versatile`: 30 RPM / 1K RPD / 12K TPM / 100K TPD):

- 35–50K tokens/plan → **~2 full plans + several revisions per day** on the free tier. That is fine for development and demos; the architecture must make it fine: hence code-over-tokens, batched prompts, and compact JSON candidate lists instead of prose context.
- 12K TPM is the binding constraint during generation → the token budgeter *paces* calls; combined with progressive SSE streaming, pacing reads as "agents working," not "slow."
- **Dev mode:** a fixture layer records every LLM call (prompt-hash → response) so reruns during development consume zero quota. Golden-set evals run against fixtures.
- **Fallback chain:** Groq 70B → `llama-3.1-8b-instant` (separate, larger free quota) for low-stakes calls (question phrasing, section polish) → cached/templated output. Model choice per call-site is config, not code.

**OpenAI $5 for the Taste Critic:** use **`gpt-4o-mini`** ($0.15/M input, $0.60/M output). A critic pass ≈ 8K in + 1.5K out ≈ **$0.002** → the $5 funds ~2,000+ critic passes. There is zero reason to burn the budget on a frontier model here; if critic quality disappoints, selectively upgrade single calls to `gpt-4o` (~$0.03/pass, still ~150 passes from the remainder). The critic gets the *draft plan + frozen profile + rubric*, returns structured findings (`{issue, severity, day/section, suggested_fix}`) that the orchestrator routes back to only the affected agents.

**Prompt discipline:** every agent prompt is a versioned file in `backend/prompts/`, has a JSON-mode output schema, includes only DAL-provided candidates (never "suggest a hotel from your knowledge"), and is covered by a golden-set eval.

### 4.5 API surface (the frontend contract)

```
POST /api/v1/trips                       → create trip from first NL message (5/hour/IP rate-limited)
GET  /api/v1/trips/{id}/stream           → SSE: agent_status | question | section_ready | plan_delta | done | error
POST /api/v1/trips/{id}/messages        → answer questions / request revisions (30/hour/trip, idempotency_key)
PUT  /api/v1/trips/{id}/profile         → structured-panel merge (partial Section-5 JSON)
GET  /api/v1/trips/{id}/plan            → current plan document (versioned JSON)
GET  /api/v1/trips/{id}/plan.pdf        → server-rendered PDF export (cached per plan_version)
GET  /api/v1/trips/{id}/plan.ics        → calendar export (Asia/Kolkata)
GET  /api/v1/trips/{id}/maps            → Google Maps multi-stop directions links, per day
POST /api/v1/trips/{id}/share           → read-only share token (optional expiry)
POST /api/v1/trips/{id}/share/revoke    → revoke a share token immediately
GET  /api/v1/shared/{token}             → PII-stripped read-only plan snapshot (rate-limited, 410 if revoked/expired)
GET  /api/v1/meta/schema                → Section-5 JSON Schema (drives the detail panel — the form is schema-generated, so backend schema evolution never breaks the panel)

# Phase 8: auth (guest cookie always implicit; these only matter once logged in)
GET    /api/v1/trips                     → "My Trips" (owner-scoped, requires Supabase JWT)
POST   /api/v1/auth/adopt                → atomically claims the guest cookie's trips for the logged-in account
DELETE /api/v1/me                        → cascades every trip an account owns (auth required)
DELETE /api/v1/trips/{id}                → guest-scoped single-trip delete (trip_id itself is the capability)
POST   /api/v1/feedback                  → thumbs-per-section plan-quality telemetry

# Phase 8: ops (nightly job's user-facing half — see app/jobs/nightly.py for the scheduled side)
GET  /api/v1/trips/{id}/stale-flags      → tombstoned-entity flags for a saved plan
POST /api/v1/trips/{id}/stays/refresh    → one-tap "find replacement" — re-runs the stays agent for one city only

GET  /admin                              → HTTP-basic-gated observability page (cost/latency/KB-freshness/budget)
```

The **plan document** is one versioned JSON tree mirroring problem-statement §8 (at-a-glance, reasoning layer, days[], stays[], logistics, ledger, practical, contingencies), where every node carries optional `rationale`, `links[]`, `verification {status, checked_at}`, and `confidence`. The frontend is a pure renderer of this tree; PDF export renders the same tree server-side (WeasyPrint). Auth: guest-mode UUID trips from day one; social login (Supabase Auth/Auth.js) added to *save* trips — never required to plan.

---

## 5. Frontend Architecture & the World-Class UI/UX Plan

### 5.1 Stack

| Concern | Choice | Why |
|---|---|---|
| Framework | **Next.js 15 (App Router) + TypeScript**, deployed on Vercel | Consumer-grade performance, streaming-friendly, free hosting, SEO for public sample itineraries |
| Styling | **Tailwind CSS v4 + shadcn/ui** as the *base layer* — heavily themed, never default-looking | Speed without the "shadcn look": custom tokens are non-negotiable |
| Motion | **Framer Motion** | The "plan assembling itself" streaming experience is a motion-design problem |
| State/data | TanStack Query + a small Zustand store; native `EventSource` for SSE | Boring and reliable |
| Map | **MapLibre GL + free tiles (Stadia/Protomaps)** — route arcs, numbered city pins, day-by-day layers | No Google Maps bill |
| Types | Generated from backend JSON Schema in CI | Contract enforcement |

### 5.2 How we actually get a state-of-the-art design (the course of action you asked about)

The honest answer to "inspiration sites vs AI tools": **both, in the right order — but neither is the foundation.** AI design tools (Stitch, v0, Claude) produce generic-beautiful output when prompted from nothing; inspiration sites produce moodboards without a system. World-class consumer UI comes from a **defined design language, iterated with AI tools as fast exploration engines, judged against real references**. Concretely, four phases:

**Phase A — Reference & taste-building (1–2 days).**
Collect 20–30 screens into a moodboard (Figma/FigJam). Sources: **Mobbin** (the single best one for real product patterns — study Airbnb's search/itinerary flows), **recent.design** and **Godly/Awwwards** for landing-page craft, **land-book** for editorial layouts, and — most importantly — the *direct competitors*: **Mindtrip.ai, Layla.ai, Wanderlog, Copilot2trip**. Steal their streaming-plan interaction patterns; note where they feel generic (that's our differentiation gap: the reasoning layer and Rajasthan-specific art direction).

**Phase B — Define the design language (2–3 days). This is the step that creates "world-class"; skipping it guarantees generic.**
- **Art direction: "modern editorial travel magazine meets Rajasthan."** Palette drawn from the place itself: sandstone/ivory base, **Jodhpur indigo** as primary, **marigold/saffron** as accent, deep maroon for depth — *used sparingly on generous whitespace*, not a costume.
- **Typography as the signature:** a characterful display serif for headlines (**Fraunces**, or Canela-class) + a clean grotesque for UI (**Inter/General Sans**). Type contrast alone separates "designed" from "template."
- Subtle Rajasthan-derived details: jharokha-arch motif in image masks/section dividers, block-print-inspired patterns at 3–5% opacity in empty states. Restraint is the rule.
- Deliverable: a tokens file (colors, type scale, spacing, radii, shadows) that themes shadcn/Tailwind, plus one designed "money screen" (the plan view) in Figma or directly in code.

**Phase C — AI-accelerated exploration (2–3 days).**
Now the AI tools multiply a defined vision instead of inventing a generic one. Feed the design language + moodboard into **Google Stitch / v0.dev / Claude** and generate 3–4 variants of each key screen; keep the best 20% of each, codify into the component library. Claude Code then builds production components *against the tokens*, which keeps every generated screen on-system.

**Phase D — The five signature experiences (built with disproportionate care).**
1. **Landing / intake:** one cinematic screen — evocative Rajasthan imagery (Unsplash/Pexels, color-graded to the palette), a single large prompt box with rotating placeholder examples, quick-tap persona chips. Zero navigation clutter.
2. **Clarify moment:** questions as elegant cards with quick-tap options + free text + "you decide" — conversational, not a form.
3. **Plan generation (the make-or-break moment):** live agent-status theatre driven by SSE — a skeleton itinerary that fills in section by section, agent chips lighting up ("🏨 Checking hotels in Udaipur…"), map drawing the route progressively. This converts a 60–90 s wait (which our rate limits make inevitable) into the product's most memorable moment.
4. **Plan document:** editorial layout — day cards with time-block spines, inline "Why?" expandables (the trust engine — one tap, never buried), verification badges with timestamps, sticky day-nav, map synced to scroll position.
5. **Trip Personality Card:** shareable, beautiful, screenshot-ready (also the viral loop).

Mobile-first at every step (most travel planning happens on phones), WCAG 2.1 AA (contrast-checked palette, keyboard nav, reduced-motion variants), Lighthouse ≥ 90.

---

## 6. Cross-Cutting Concerns

- **Observability:** every agent step and LLM call logged (`agent_traces`, `llm_calls`: tokens, latency, cost, prompt version). A `/admin` page (or Grafana later) shows per-plan cost, per-agent latency, verification failure rate, KB freshness per source. **Langfuse (free self-hosted) is the upgrade path** for trace visualization.
- **Evaluation:** `evals/golden_trips/` — 10–15 personas × inputs from problem-statement §4, each with expert-written rubric checks (constraints satisfied? closed-day violations? taste fit?). Plus `evals/query_bank.yaml` (§3.1): 150+ query archetypes across all sixteen knowledge domains, each asserted to resolve to ≥3 sourced KB entities — the KB-coverage regression test. Runs against LLM fixtures in CI, live weekly. Every prompt change gets a regression run.
- **Security & privacy:** PII fields encrypted at column level; rate limiting on the free prompt box (IP + fingerprint); Groq/OpenAI data-retention flags set; delete-my-data endpoint; no user data in prompts beyond the profile itself.
- **Cost ceiling:** the entire system runs on free tiers (Groq, Neon/Supabase, Vercel, Railway hobby, Google Places credit) + the $5 OpenAI credit. The orchestrator enforces a hard per-plan budget (tokens + external calls) and refuses gracefully past it.

---

## 7. Repository Layout

```
/
├── Docs/                      # this file, problem statement, ADRs
├── backend/
│   ├── app/
│   │   ├── api/               # FastAPI routers (v1), SSE
│   │   ├── orchestrator/      # state machine, blackboard, token budgeter
│   │   ├── agents/            # one module per agent (code core + optional llm step)
│   │   ├── dal/               # data access layer, hybrid retrieval
│   │   ├── llm/               # groq/openai clients, rate limiter, fixtures
│   │   ├── models/            # Pydantic: traveller schema, plan document, KB entities
│   │   └── prompts/           # versioned prompt files
│   ├── ingestion/
│   │   ├── sources/           # one scraper per source (common interface)
│   │   ├── normalize/         # parsers, entity resolution, enrichment
│   │   └── jobs.py            # APScheduler schedules
│   ├── evals/                 # golden trips + rubrics
│   ├── alembic/               # migrations
│   └── docker-compose.yml     # api + worker + postgres
└── frontend/
    ├── app/                   # Next.js App Router
    ├── components/            # themed shadcn + custom (day-card, why-expandable, agent-theatre, map)
    ├── lib/                   # SSE client, generated API types
    └── design/                # tokens, moodboard notes, art-direction doc
```

---

## 8. Build Order

| Milestone | Scope | Exit test |
|---|---|---|
| **M0 — Contract** | Section-5 Pydantic schema + plan-document schema + generated TS types | Both apps compile against the same types |
| **M1 — KB seed** | Postgres schema; ingest Tier-1 sources + official monument data for the 5 classic cities + Bundi/Pushkar; road matrix via OSRM | DAL answers: "stays in Udaipur, heritage, ≤₹8k, lake view" with real, linked rows |
| **M2 — Planning spine** | Orchestrator + intent → clarify → route → itinerary → compose, Groq-budgeted, SSE streaming | One NL prompt → coherent streamed 5-day plan with real KB entities and rationale |
| **M3 — Frontend core** | Phases A–B design work; landing, clarify, agent-theatre, plan document | The money screen exists; plan renders beautifully on a phone |
| **M4 — Full agent roster** | Stays/transport/food/experiences/budget agents + Taste Critic (OpenAI) + Verification | Golden-trip evals pass; zero closed-day violations; every link verified |
| **M5 — Ship** | PDF/ics/share, guest auth, KB expansion to offbeat Rajasthan, nightly refresh jobs, observability page | Phase-1 goals of the problem statement demonstrably met |

---

## Appendix A — Key trade-offs decided here

| Decision | Alternative rejected | Reason |
|---|---|---|
| Offline-built KB + plan-time verification | Live search/scrape at plan time | Latency, rate limits, fragility; KB gives hallucination-proof grounding and free-tier survival |
| Hand-rolled orchestrator | LangChain/CrewA I/AutoGen | Token budget demands exact control; frameworks add overhead and obscure failure modes |
| Deterministic scoring + LLM prose | LLM-does-everything agents | Groq free tier makes LLM-everything impossible; code is also more testable and *more* correct for math/constraints |
| Postgres + pgvector (one DB) | Dedicated vector DB (Pinecone/Chroma) + separate stores | Data is small; one database = simpler ops, real joins between filters and vectors |
| gpt-4o-mini critic | GPT-4-class critic | 2,000+ critic passes vs ~150 from $5; structured-rubric critique works well at mini tier; selective upgrade path kept |
| Next.js/Vercel frontend, FastAPI backend | Full-stack Next.js or Python-rendered UI | Clean separation (explicit requirement), each side uses its best-in-class ecosystem |
