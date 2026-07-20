import { create } from "zustand";

/**
 * Client-tracked overlay of "what we know about this traveller's profile
 * this session" — clarify-card answers and detail-panel edits both write
 * here. This is *not* a mirror of the backend's canonical profile: the API
 * surface (backend/app/api/trips.py) only exposes `PUT /profile` (merge)
 * and `GET /plan`, deliberately no `GET /profile` read-back (the chat path
 * is the source of truth; the panel only ever needs to know what *this*
 * session has explicitly captured, not replay server state). Provenance
 * shown in the detail panel and the Trip Personality Card is therefore
 * "explicit" for anything recorded here, "unknown" otherwise — an honest
 * reading of phase-7 §4.6's "provenance state... when known".
 */
export interface ProfileDraftState {
  /** Dotted-path → value, e.g. "taste.iconic_offbeat_dial" → 6. */
  known: Record<string, unknown>;
  setField: (path: string, value: unknown) => void;
  setMany: (fields: Record<string, unknown>) => void;
  reset: () => void;
}

export const useProfileDraftStore = create<ProfileDraftState>((set, get) => ({
  known: {},
  setField: (path, value) => set({ known: { ...get().known, [path]: value } }),
  setMany: (fields) => set({ known: { ...get().known, ...fields } }),
  reset: () => set({ known: {} }),
}));

/** Builds a nested TravellerProfile-shaped object (for personality-card / archetype computation) out of the flat known-fields overlay, seeded onto an optional base. */
export function draftToProfileShape(known: Record<string, unknown>, base?: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = base ? structuredClone(base) : {};
  for (const [path, value] of Object.entries(known)) {
    const [groupKey, fieldKey] = path.split(".");
    const group = (out[groupKey] as Record<string, unknown> | undefined) ?? {};
    group[fieldKey] = { value, status: "explicit", confidence: null };
    out[groupKey] = group;
  }
  return out;
}
