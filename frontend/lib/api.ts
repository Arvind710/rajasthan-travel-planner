import { z } from "zod";
import { getDataMode } from "@/lib/fixtures";
import type { PlanDocument } from "@/lib/types/plan";
import type { TravellerProfile } from "@/lib/types/traveller";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const isDev = process.env.NODE_ENV !== "production";

/**
 * Thin typed client over the trip endpoints (backend/app/api/trips.py).
 * Response *envelopes* are zod-parsed in dev only — a fast smoke check that
 * the backend contract hasn't silently drifted, not a re-implementation of
 * the generated PlanDocument/TravellerProfile shapes (those come from
 * lib/types/*, generated straight off the backend's JSON Schema).
 */

const createTripResponseSchema = z.object({ trip_id: z.string() });
const messageResponseSchema = z.object({ status: z.string(), state: z.string() });
const getPlanResponseSchema = z.object({ state: z.string(), plan: z.unknown().nullable() });

async function parseJson<T>(res: Response, schema: z.ZodType<T>): Promise<T> {
  const body: unknown = await res.json();
  if (isDev) {
    const result = schema.safeParse(body);
    if (!result.success) {
      console.error("API response failed contract check", result.error.issues, body);
      throw new Error("API response did not match the expected shape (see console)");
    }
    return result.data;
  }
  return body as T;
}

/** Phase 8 §4.5/EC-I-06: thrown on a 429 so callers can render the warm,
 * specific copy the phase's acceptance criteria calls for, instead of the
 * generic network-error message every other failure gets. */
export class RateLimitError extends Error {
  constructor(
    public readonly retryAfterSeconds: number | null,
    message = "You've hit the limit for now — please try again shortly, or continue an existing trip.",
  ) {
    super(message);
    this.name = "RateLimitError";
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (res.status === 429) {
    const retryAfterHeader = res.headers.get("retry-after");
    const body = (await res.json().catch(() => null)) as { message?: string } | null;
    throw new RateLimitError(retryAfterHeader ? Number(retryAfterHeader) : null, body?.message);
  }
  if (!res.ok) {
    throw new Error(`API ${init?.method ?? "GET"} ${path} failed: ${res.status} ${res.statusText}`);
  }
  return res;
}

export async function createTrip(message: string): Promise<{ tripId: string }> {
  const res = await request("/api/v1/trips", { method: "POST", body: JSON.stringify({ message }) });
  const data = await parseJson(res, createTripResponseSchema);
  return { tripId: data.trip_id };
}

export async function postMessage(tripId: string, message: string): Promise<{ status: string; state: string }> {
  const res = await request(`/api/v1/trips/${tripId}/messages`, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
  return parseJson(res, messageResponseSchema);
}

export async function putProfile(
  tripId: string,
  partial: Partial<TravellerProfile>,
): Promise<TravellerProfile> {
  const res = await request(`/api/v1/trips/${tripId}/profile`, {
    method: "PUT",
    body: JSON.stringify(partial),
  });
  return (await res.json()) as TravellerProfile;
}

export async function getPlan(tripId: string): Promise<{ state: string; plan: PlanDocument | null }> {
  const res = await request(`/api/v1/trips/${tripId}/plan`);
  const data = await parseJson(res, getPlanResponseSchema);
  return { state: data.state, plan: (data.plan as PlanDocument | null) ?? null };
}

export function tripStreamUrl(tripId: string): string {
  return `${API_BASE_URL}/api/v1/trips/${tripId}/stream`;
}

// --- Phase 8: exports, sharing, account, feedback -----------------------

export function planPdfUrl(tripId: string): string {
  return `${API_BASE_URL}/api/v1/trips/${tripId}/plan.pdf`;
}

export function planIcsUrl(tripId: string): string {
  return `${API_BASE_URL}/api/v1/trips/${tripId}/plan.ics`;
}

export async function getMapsLinks(tripId: string): Promise<{ links: { day_number: number; maps_url: string }[] }> {
  const res = await request(`/api/v1/trips/${tripId}/maps`);
  return (await res.json()) as { links: { day_number: number; maps_url: string }[] };
}

export async function shareTrip(
  tripId: string,
  expiresInDays?: number,
): Promise<{ token: string; shareUrl: string; expiresAt: string | null }> {
  const res = await request(`/api/v1/trips/${tripId}/share`, {
    method: "POST",
    body: JSON.stringify({ expires_in_days: expiresInDays ?? null }),
  });
  const data = (await res.json()) as { token: string; share_url: string; expires_at: string | null };
  return { token: data.token, shareUrl: data.share_url, expiresAt: data.expires_at };
}

export async function revokeShare(tripId: string, token?: string): Promise<{ revokedCount: number }> {
  const res = await request(`/api/v1/trips/${tripId}/share/revoke`, {
    method: "POST",
    body: JSON.stringify({ token: token ?? null }),
  });
  const data = (await res.json()) as { revoked_count: number };
  return { revokedCount: data.revoked_count };
}

/** Fetches a shared-link snapshot directly (no auth, no cookie needed — the
 * token itself is the capability). Returns `null` on a 410/404 (revoked,
 * expired, or never existed — deliberately indistinguishable, EC-I-03). */
export async function getSharedPlan(token: string): Promise<PlanDocument | null> {
  const res = await fetch(`${API_BASE_URL}/api/v1/shared/${token}`, { cache: "no-store" });
  if (!res.ok) return null;
  const data = (await res.json()) as { plan: PlanDocument };
  return data.plan;
}

export async function postFeedback(
  tripId: string,
  section: string,
  rating: "up" | "down",
  comment?: string,
): Promise<void> {
  await request("/api/v1/feedback", {
    method: "POST",
    body: JSON.stringify({ trip_id: tripId, section, rating, comment: comment ?? null }),
  });
}

export async function adoptGuestTrips(
  accessToken: string,
): Promise<{ adoptedTripIds: string[]; alreadyClaimedByOther: boolean }> {
  const res = await request("/api/v1/auth/adopt", {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const data = (await res.json()) as { adopted_trip_ids: string[]; already_claimed_by_other: boolean };
  return { adoptedTripIds: data.adopted_trip_ids, alreadyClaimedByOther: data.already_claimed_by_other };
}

export async function listMyTrips(accessToken: string): Promise<{ tripId: string; createdAt: string }[]> {
  const res = await request("/api/v1/trips", { headers: { Authorization: `Bearer ${accessToken}` } });
  const data = (await res.json()) as { trip_id: string; created_at: string }[];
  return data.map((t) => ({ tripId: t.trip_id, createdAt: t.created_at }));
}

/** Deletes every trip an authenticated account owns (§4.5 delete-my-data). */
export async function deleteMe(accessToken: string): Promise<void> {
  await request("/api/v1/me", { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
}

/** Guest-equivalent, trip-scoped delete — no login needed, `tripId` is
 * itself the capability (same model every other trip endpoint uses). */
export async function deleteTrip(tripId: string): Promise<void> {
  await request(`/api/v1/trips/${tripId}`, { method: "DELETE" });
}

/** Problem-statement §12 client-fireable events (EV-P9-05) — the only two
 * `backend/app/api/events.py::CLIENT_FIREABLE_EVENTS` accepts. Best-effort:
 * never throws, never blocks the interaction it's attached to (a booking
 * link click must navigate even if this fails), and is a no-op in fixture
 * mode (no backend to send it to, and fixture-mode e2e runs shouldn't
 * depend on network calls the harness doesn't mock).
 */
export type ClientFireableEvent = "link_clicked" | "felt_personal_survey";

export function trackProductEvent(
  name: ClientFireableEvent,
  tripId: string | null,
  properties: Record<string, unknown> = {},
): void {
  if (getDataMode() !== "live") return;
  fetch(`${API_BASE_URL}/api/v1/events`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    keepalive: true,
    body: JSON.stringify({ name, trip_id: tripId, properties }),
  }).catch(() => {
    /* best-effort telemetry — a failed send is never surfaced to the user */
  });
}
