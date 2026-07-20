import { TripPageClient } from "@/app/trip/[id]/trip-page-client";

export default async function TripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TripPageClient tripId={id} />;
}
