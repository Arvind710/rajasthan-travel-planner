import fs from "node:fs";
import path from "node:path";
import type { PlanDocument } from "@/lib/types/plan";

/**
 * Phase 9 §4.4: reads the committed, script-generated SEO sample itinerary
 * content (`frontend/content/itineraries/*.json`, produced by
 * `backend/scripts/generate_seo_itineraries.py` from real replay-mode
 * plans -- see that script's docstring). Never generated at request time on
 * the public route (the phase's own guardrail: "no dynamic generation on
 * public routes") -- this only reads what's already on disk at build time.
 */

const CONTENT_DIR = path.join(process.cwd(), "content", "itineraries");

export interface ItineraryManifestEntry {
  slug: string;
  title: string;
  description: string;
  days: number;
}

export interface ItineraryContent {
  slug: string;
  title: string;
  description: string;
  plan: PlanDocument;
}

export function listItineraries(): ItineraryManifestEntry[] {
  const manifestPath = path.join(CONTENT_DIR, "manifest.json");
  if (!fs.existsSync(manifestPath)) return [];
  return JSON.parse(fs.readFileSync(manifestPath, "utf-8")) as ItineraryManifestEntry[];
}

export function getItinerary(slug: string): ItineraryContent | null {
  const filePath = path.join(CONTENT_DIR, `${slug}.json`);
  if (!fs.existsSync(filePath)) return null;
  const raw = JSON.parse(fs.readFileSync(filePath, "utf-8")) as {
    plan: PlanDocument;
    title: string;
    description: string;
  };
  return { slug, title: raw.title, description: raw.description, plan: raw.plan };
}

export const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL ?? "https://rajasthan-planner.example.com";

/** Phase 9 §4.4: `TouristTrip` JSON-LD for an itinerary page, validated by
 * `tests/unit/itineraries-jsonld.test.ts`. Pulled out of the page component
 * so it's directly unit-testable without rendering Next.js server
 * components. */
export function touristTripJsonLd(itinerary: ItineraryContent, url: string) {
  return {
    "@context": "https://schema.org",
    "@type": "TouristTrip",
    name: itinerary.title,
    description: itinerary.description,
    url,
    itinerary: {
      "@type": "ItemList",
      itemListElement: (itinerary.plan.days ?? []).map((day, i) => ({
        "@type": "ListItem",
        position: i + 1,
        item: {
          "@type": "TouristAttraction",
          name: day.theme || `Day ${day.day_number}`,
          description: day.rationale ?? undefined,
        },
      })),
    },
  };
}
