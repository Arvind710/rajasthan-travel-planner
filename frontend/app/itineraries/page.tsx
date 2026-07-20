import type { Metadata } from "next";
import Link from "next/link";
import { listItineraries, SITE_URL } from "@/lib/itineraries";

export const metadata: Metadata = {
  title: "Sample Rajasthan Itineraries | Rajasthan Trip Planner",
  description:
    "Real Rajasthan trip plans our multi-agent planner generated, across first-timer, luxury, solo, photography, and offbeat trip styles.",
  alternates: { canonical: `${SITE_URL}/itineraries` },
};

export default function ItinerariesIndexPage() {
  const itineraries = listItineraries();

  return (
    <main className="mx-auto min-h-screen max-w-3xl px-4 py-12 sm:px-6">
      <h1 className="text-h1 text-fg-primary">Sample Rajasthan itineraries</h1>
      <p className="mt-2 text-body text-fg-secondary">
        Real plans our multi-agent planner generated, one per trip style. Every one links to a full, day-by-day
        itinerary — use it as a starting point, or{" "}
        <Link href="/" className="text-fg-link underline underline-offset-2 hover:no-underline">
          plan your own from scratch
        </Link>
        .
      </p>
      <ul className="mt-8 flex flex-col gap-4">
        {itineraries.map((entry) => (
          <li key={entry.slug} className="rounded-xl border border-border-subtle p-4">
            <Link
              href={`/itineraries/${entry.slug}`}
              className="text-h3 text-fg-primary underline-offset-2 hover:underline"
            >
              {entry.title}
            </Link>
            <p className="mt-1 text-small text-fg-tertiary">{entry.description}</p>
            <p className="mt-1 text-caption text-fg-tertiary">{entry.days} days</p>
          </li>
        ))}
      </ul>
    </main>
  );
}
