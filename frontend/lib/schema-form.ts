import { getDataMode } from "@/lib/fixtures";
import { API_BASE_URL } from "@/lib/api";
import { TRAVELLER_PROFILE_SCHEMA } from "@/lib/fixtures/traveller-profile-schema";

/**
 * Generic JSON-Schema walker driving the structured detail panel (phase-7
 * §4.6). This is deliberately schema-*generated*, not schema-*informed*: the
 * acceptance criterion (phase-7 §6) is that adding a field to the backend's
 * TravellerProfile model and regenerating types/schema makes it appear in
 * the panel with zero changes to this file or any component that imports
 * it. Every type-detection branch below therefore has a generic fallback
 * (never "unsupported field, crash" or "silently omitted") — see
 * `describeField`. A small `KNOWN_FIELD_COPY` table adds nicer pole labels
 * for the handful of fields the design already has copy for; anything not
 * in that table still renders correctly, just with generic labels.
 */

export interface JsonSchema {
  $defs?: Record<string, JsonSchema>;
  $ref?: string;
  type?: string;
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
  enum?: (string | number)[];
  anyOf?: JsonSchema[];
  additionalProperties?: JsonSchema | boolean;
  propertyNames?: JsonSchema;
  minimum?: number;
  maximum?: number;
  title?: string;
  default?: unknown;
  [k: string]: unknown;
}

export type FieldKind = "text" | "number" | "boolean" | "dial" | "enum-single" | "enum-multi" | "string-list" | "dict-number" | "unknown";

export interface FieldDescriptor {
  /** Dotted path into TravellerProfile, e.g. "taste.iconic_offbeat_dial". */
  path: string;
  key: string;
  groupKey: string;
  title: string;
  kind: FieldKind;
  enumOptions?: string[];
  min?: number;
  max?: number;
  poleZeroLabel?: string;
  poleTenLabel?: string;
}

export interface SchemaGroup {
  key: string;
  title: string;
  fields: FieldDescriptor[];
}

/** Problem-statement §5.1–§5.7 section titles, keyed by the TravellerProfile field name that carries each group. Any *new* top-level group the backend adds still renders — just titled by a humanized key instead of this curated copy. */
const GROUP_TITLES: Record<string, string> = {
  fundamentals: "Trip Fundamentals",
  party: "Traveller Composition & Constraints",
  budget: "Budget & Spend Philosophy",
  taste: "Interests, Taste & Style",
  accommodation: "Accommodation Preferences",
  transport: "Transport & Logistics Preferences",
  contextual: "Contextual & Environmental Inputs",
};

/** Curated pole-label copy for known 0–10 dial fields. A dial field not listed here still renders as a TasteDialSlider, just with generic "0"/"10" pole labels. */
const KNOWN_DIAL_COPY: Record<string, { poleZeroLabel: string; poleTenLabel: string }> = {
  iconic_offbeat_dial: { poleZeroLabel: "Iconic", poleTenLabel: "Offbeat" },
  luxury_authenticity_dial: { poleZeroLabel: "Luxury", poleTenLabel: "Authenticity" },
  crowd_tolerance: { poleZeroLabel: "Avoids crowds", poleTenLabel: "Loves buzz" },
  guided_independent: { poleZeroLabel: "Guided", poleTenLabel: "Independent" },
};

function humanize(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function resolveRef(root: JsonSchema, schema: JsonSchema): JsonSchema {
  if (!schema.$ref) return schema;
  const path = schema.$ref.replace(/^#\//, "").split("/");
  let node: unknown = root;
  for (const segment of path) {
    if (typeof node !== "object" || node === null) return schema;
    node = (node as Record<string, unknown>)[segment];
  }
  return (node as JsonSchema) ?? schema;
}

/** The non-null branch of a `{value?: T | null}` slot's `anyOf`, resolved through any `$ref`. */
function unwrapNullable(root: JsonSchema, schema: JsonSchema): JsonSchema {
  const resolved = resolveRef(root, schema);
  if (!resolved.anyOf) return resolved;
  const nonNull = resolved.anyOf.find((s) => resolveRef(root, s).type !== "null") ?? resolved.anyOf[0];
  return resolveRef(root, nonNull);
}

function describeField(root: JsonSchema, groupKey: string, fieldKey: string, slotSchema: JsonSchema): FieldDescriptor {
  const path = `${groupKey}.${fieldKey}`;
  const base: Omit<FieldDescriptor, "kind"> = { path, key: fieldKey, groupKey, title: humanize(fieldKey) };

  const slot = resolveRef(root, slotSchema);
  const valueSchema = slot.properties?.value;
  if (!valueSchema) return { ...base, kind: "unknown" };

  const value = unwrapNullable(root, valueSchema);

  if (Array.isArray(value.enum)) {
    return { ...base, kind: "enum-single", enumOptions: value.enum.map(String) };
  }

  if (value.type === "array") {
    const items = value.items ? resolveRef(root, value.items) : undefined;
    if (items?.enum) return { ...base, kind: "enum-multi", enumOptions: items.enum.map(String) };
    if (items?.type === "string") return { ...base, kind: "string-list" };
    return { ...base, kind: "unknown" };
  }

  if (value.type === "object") {
    return { ...base, kind: "dict-number" };
  }

  if (value.type === "integer" || value.type === "number") {
    // The backend's Slot[int] wrapper is shared by every integer field
    // (trip_duration, date_flexibility, the taste dials, ...) with no
    // per-field `ge`/`le` constraint declared, so `minimum`/`maximum` never
    // actually appear in the emitted JSON Schema — a min===0/max===10 check
    // against the schema itself would never fire. Dial-ness is therefore
    // read off the field's own name instead: every dial in the contract is
    // named `..._dial` (CLAUDE.md's "dial polarity" section), plus the two
    // taste-scale fields the design already has copy for. A new integer
    // field not matching either still renders correctly as a plain number
    // input — the fallback is functional, just not slider-styled.
    const isDial = fieldKey.endsWith("_dial") || fieldKey in KNOWN_DIAL_COPY;
    if (isDial) {
      const copy = KNOWN_DIAL_COPY[fieldKey];
      return {
        ...base,
        kind: "dial",
        min: value.minimum ?? 0,
        max: value.maximum ?? 10,
        poleZeroLabel: copy?.poleZeroLabel ?? "0",
        poleTenLabel: copy?.poleTenLabel ?? "10",
      };
    }
    return { ...base, kind: "number", min: value.minimum, max: value.maximum };
  }

  if (value.type === "boolean") return { ...base, kind: "boolean" };
  if (value.type === "string") return { ...base, kind: "text" };

  return { ...base, kind: "unknown" };
}

/** Walks the full TravellerProfile JSON Schema into accordion-section groups, per phase-7 §4.6. Purely structural — no hand-authored knowledge of which fields exist beyond the (optional, gracefully-defaulted) copy tables above. */
export function parseProfileSchema(root: JsonSchema): SchemaGroup[] {
  const topProps = root.properties ?? {};
  const groups: SchemaGroup[] = [];

  for (const [groupKey, groupRef] of Object.entries(topProps)) {
    if (groupKey === "schema_version") continue;
    const groupSchema = resolveRef(root, groupRef);
    const fieldEntries = Object.entries(groupSchema.properties ?? {});
    const fields = fieldEntries.map(([fieldKey, fieldSchema]) => describeField(root, groupKey, fieldKey, fieldSchema));
    groups.push({ key: groupKey, title: GROUP_TITLES[groupKey] ?? humanize(groupKey), fields });
  }

  return groups;
}

/** Fixture mode returns a checked-in schema snapshot; live mode always fetches the real thing fresh (so a backend schema change is visible without a frontend deploy). */
export async function fetchTravellerProfileSchema(): Promise<JsonSchema> {
  if (getDataMode() === "fixture") return TRAVELLER_PROFILE_SCHEMA;
  const res = await fetch(`${API_BASE_URL}/api/v1/meta/schema`);
  if (!res.ok) throw new Error(`GET /meta/schema failed: ${res.status}`);
  return (await res.json()) as JsonSchema;
}

export type Provenance = "explicit" | "inferred" | "unknown";

/** Reads a dotted FieldDescriptor.path's current value out of a TravellerProfile-shaped object (each leaf being a `{value, status, confidence}` slot). */
export function readSlotAt(profile: Record<string, unknown> | null | undefined, path: string): { value: unknown; status: Provenance } {
  if (!profile) return { value: null, status: "unknown" };
  const [groupKey, fieldKey] = path.split(".");
  const group = profile[groupKey] as Record<string, unknown> | undefined;
  const slot = group?.[fieldKey] as { value?: unknown; status?: Provenance } | undefined;
  return { value: slot?.value ?? null, status: slot?.status ?? "unknown" };
}

/** Builds a `{group: {field: {value, status: "explicit", confidence: null}}}` partial for PUT /profile from one field edit. */
export function buildProfilePatch(path: string, value: unknown): Record<string, unknown> {
  const [groupKey, fieldKey] = path.split(".");
  return { [groupKey]: { [fieldKey]: { value, status: "explicit", confidence: null } } };
}
