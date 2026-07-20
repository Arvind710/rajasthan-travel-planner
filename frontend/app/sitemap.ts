import type { MetadataRoute } from "next";
import { listItineraries, SITE_URL } from "@/lib/itineraries";

/**
 * Phase 9 §4.6 launch checklist: robots.txt + sitemap. Next.js's
 * file-convention sitemap (served at /sitemap.xml automatically).
 */
export default function sitemap(): MetadataRoute.Sitemap {
  const staticRoutes: MetadataRoute.Sitemap = [
    { url: SITE_URL, changeFrequency: "weekly", priority: 1.0 },
    { url: `${SITE_URL}/itineraries`, changeFrequency: "weekly", priority: 0.8 },
    { url: `${SITE_URL}/privacy`, changeFrequency: "yearly", priority: 0.3 },
    { url: `${SITE_URL}/affiliate-disclosure`, changeFrequency: "yearly", priority: 0.2 },
  ];

  const itineraryRoutes: MetadataRoute.Sitemap = listItineraries().map((entry) => ({
    url: `${SITE_URL}/itineraries/${entry.slug}`,
    changeFrequency: "monthly",
    priority: 0.7,
  }));

  return [...staticRoutes, ...itineraryRoutes];
}
