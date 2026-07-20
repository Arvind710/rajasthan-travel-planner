import { describe, expect, it } from "vitest";
import { getItinerary, listItineraries, SITE_URL, touristTripJsonLd } from "@/lib/itineraries";

/**
 * Phase 9 §4.6 / EV-P9-08: JSON-LD validator for the 6 SEO sample
 * itinerary pages -- every committed itinerary must produce structurally
 * valid `TouristTrip` JSON-LD (schema.org required/expected fields present,
 * itinerary items non-empty, JSON actually parses).
 */
describe("SEO itinerary JSON-LD", () => {
  const manifest = listItineraries();

  it("has at least 6 committed itineraries", () => {
    expect(manifest.length).toBeGreaterThanOrEqual(6);
  });

  it.each(manifest.map((entry) => entry.slug))("produces valid TouristTrip JSON-LD for %s", (slug) => {
    const itinerary = getItinerary(slug);
    expect(itinerary).not.toBeNull();
    if (!itinerary) return;

    const jsonLd = touristTripJsonLd(itinerary, `${SITE_URL}/itineraries/${slug}`);

    // Round-trips through JSON exactly like the page's dangerouslySetInnerHTML does.
    const parsed = JSON.parse(JSON.stringify(jsonLd));

    expect(parsed["@context"]).toBe("https://schema.org");
    expect(parsed["@type"]).toBe("TouristTrip");
    expect(typeof parsed.name).toBe("string");
    expect(parsed.name.length).toBeGreaterThan(0);
    expect(typeof parsed.description).toBe("string");
    expect(parsed.description.length).toBeGreaterThan(0);
    expect(parsed.url).toBe(`${SITE_URL}/itineraries/${slug}`);

    expect(parsed.itinerary["@type"]).toBe("ItemList");
    expect(Array.isArray(parsed.itinerary.itemListElement)).toBe(true);
    expect(parsed.itinerary.itemListElement.length).toBeGreaterThan(0);

    for (const [i, listItem] of parsed.itinerary.itemListElement.entries()) {
      expect(listItem["@type"]).toBe("ListItem");
      expect(listItem.position).toBe(i + 1);
      expect(listItem.item["@type"]).toBe("TouristAttraction");
      expect(typeof listItem.item.name).toBe("string");
      expect(listItem.item.name.length).toBeGreaterThan(0);
    }

    // itemListElement count matches the actual plan day count (no dropped days).
    expect(parsed.itinerary.itemListElement.length).toBe(itinerary.plan.days?.length ?? 0);
  });

  it("every manifest entry has a matching content file", () => {
    for (const entry of manifest) {
      expect(getItinerary(entry.slug)).not.toBeNull();
    }
  });
});
