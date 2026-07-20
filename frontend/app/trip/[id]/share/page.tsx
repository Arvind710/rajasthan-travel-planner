import { TripPageClient } from "@/app/trip/[id]/trip-page-client";

/**
 * Share-view read-only page (phase-7 §4, route only — token wiring lands in
 * Phase 8 per the phase's explicit scope cut). Renders the same plan
 * document read-only: no revision composer, no detail panel, and a "shared"
 * banner. Once Phase 8 adds `POST /trips/{id}/share` + a real token, this
 * route swaps `id` for the share token and the backend enforces read-only
 * access server-side; today it reuses the trip id directly, purely for the
 * UI shape.
 */
export default async function SharedTripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TripPageClient tripId={id} readOnly />;
}
