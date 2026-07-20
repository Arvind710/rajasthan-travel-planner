import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/itineraries";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [{ userAgent: "*", allow: "/", disallow: ["/trip/", "/s/", "/trips"] }],
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
