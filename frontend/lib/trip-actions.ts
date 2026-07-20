import { getDataMode } from "@/lib/fixtures";
import { createTrip as apiCreateTrip, postMessage as apiPostMessage, putProfile as apiPutProfile } from "@/lib/api";
import type { TravellerProfile } from "@/lib/types/traveller";

/**
 * Fixture/live branch point for every trip-mutating action, so screens
 * don't scatter `getDataMode()` checks. Fixture mode never touches the
 * network — the fixture SSE pump (lib/use-trip-stream.ts's
 * `advanceFixtureScript`/`playFixtureFrames`) is the thing that actually
 * advances state in that mode; these functions just skip the real HTTP call.
 */

export async function startTrip(message: string): Promise<{ tripId: string }> {
  if (getDataMode() === "fixture") {
    return { tripId: crypto.randomUUID() };
  }
  return apiCreateTrip(message);
}

export async function sendTripMessage(tripId: string, message: string): Promise<void> {
  if (getDataMode() === "fixture") return;
  await apiPostMessage(tripId, message);
}

export async function mergeProfile(tripId: string, partial: Partial<TravellerProfile>): Promise<void> {
  if (getDataMode() === "fixture") return;
  await apiPutProfile(tripId, partial);
}
