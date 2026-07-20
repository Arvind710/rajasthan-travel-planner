import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Link from "next/link";
import { Sparkles } from "lucide-react";
import { TrimmedItineraryView } from "@/components/product/trimmed-itinerary-view";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { Button } from "@/components/ui/button";
import { getItinerary, listItineraries, SITE_URL, touristTripJsonLd } from "@/lib/itineraries";

/**
 * Phase 9 §4.4: public, statically-generated SEO sample itinerary pages --
 * trimmed read-only plan view + a CTA into intake. Content is a committed,
 * script-generated real plan (see lib/itineraries.ts), never generated on
 * this route at request time.
 */

export function generateStaticParams() {
  return listItineraries().map((entry) => ({ slug: entry.slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const itinerary = getItinerary(slug);
  if (!itinerary) return {};

  const url = `${SITE_URL}/itineraries/${slug}`;
  return {
    title: `${itinerary.title} | Rajasthan Trip Planner`,
    description: itinerary.description,
    alternates: { canonical: url },
    openGraph: {
      title: itinerary.title,
      description: itinerary.description,
      url,
      type: "article",
    },
    twitter: {
      card: "summary_large_image",
      title: itinerary.title,
      description: itinerary.description,
    },
  };
}

export default async function ItineraryPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const itinerary = getItinerary(slug);
  if (!itinerary) notFound();

  const url = `${SITE_URL}/itineraries/${slug}`;
  const jsonLd = touristTripJsonLd(itinerary, url);

  const headerActions = (
    <Button asChild size="sm">
      <Link href="/">
        <Sparkles className="h-4 w-4" aria-hidden="true" />
        Plan your own trip
      </Link>
    </Button>
  );

  return (
    <main className="min-h-screen bg-surface-page">
      {/* Static, script-generated JSON we authored ourselves, not user input. */}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <div className="mx-auto max-w-5xl px-4 pt-4 sm:px-6">
        <AdvisoryBanner tone="neutral" icon="info" title="Sample itinerary">
          A real plan our multi-agent planner generated for this trip type. Yours will be tailored to your own
          dates, budget, and taste.
        </AdvisoryBanner>
      </div>
      <div className="mx-auto max-w-5xl px-4 sm:px-6">{headerActions}</div>
      <TrimmedItineraryView plan={itinerary.plan} />
    </main>
  );
}
