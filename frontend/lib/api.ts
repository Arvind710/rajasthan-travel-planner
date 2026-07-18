import { z } from "zod";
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

async function request(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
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
