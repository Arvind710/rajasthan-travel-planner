import type { TravellerProfile } from "@/lib/types/traveller";

/**
 * Trip Personality Card archetype table (phase-7 §4.5, problem-statement §10
 * "Trip Personality Card"). Deterministic taste-vector → archetype mapping:
 * given the same profile, `computeArchetype` always returns the same
 * archetype (no randomness, no LLM call — the delight feature must never
 * cost a Groq/OpenAI token or vary run to run). Rules are evaluated in
 * order; the first match wins. `balanced-explorer` always matches, so the
 * function is total over every possible profile.
 *
 * Dial polarity (CLAUDE.md, contract-wide): `iconic_offbeat_dial` 0=iconic,
 * 10=offbeat; `luxury_authenticity_dial` 0=luxury, 10=authenticity.
 */

export interface Archetype {
  id: string;
  name: string;
  tagline: string;
  /** lucide-react icon name (kept as a string, not a component, so this table stays a plain data module the personality-card component maps to icons). */
  glyph: string;
}

export const ARCHETYPES: Record<string, Archetype> = {
  "slow-burn-romantic": {
    id: "slow-burn-romantic",
    name: "Slow-Burn Romantic",
    tagline: "with a street-food streak",
    glyph: "Heart",
  },
  "palace-purist": {
    id: "palace-purist",
    name: "Palace Purist",
    tagline: "polished comfort, the classic circuit, done properly",
    glyph: "Castle",
  },
  "dune-wanderer": {
    id: "dune-wanderer",
    name: "Dune Wanderer",
    tagline: "chasing quiet horizons past the tour-bus stops",
    glyph: "Sunset",
  },
  "fort-devotee": {
    id: "fort-devotee",
    name: "Fort Devotee",
    tagline: "rampart by rampart, dynasty by dynasty",
    glyph: "Landmark",
  },
  "craft-hunter": {
    id: "craft-hunter",
    name: "Craft Hunter",
    tagline: "block-prints, blue pottery, and the workshops behind them",
    glyph: "Scissors",
  },
  "wildlife-tracker": {
    id: "wildlife-tracker",
    name: "Wildlife Tracker",
    tagline: "dawn zones and patient waiting",
    glyph: "PawPrint",
  },
  "festival-chaser": {
    id: "festival-chaser",
    name: "Festival Chaser",
    tagline: "drawn to the noise, the color, the crowd",
    glyph: "PartyPopper",
  },
  "offbeat-purist": {
    id: "offbeat-purist",
    name: "Offbeat Purist",
    tagline: "if it's in a guidebook, it's already too crowded",
    glyph: "Compass",
  },
  "iconic-completionist": {
    id: "iconic-completionist",
    name: "Iconic-Circuit Completionist",
    tagline: "dawn to dusk, every headline sight ticked off",
    glyph: "ListChecks",
  },
  "foodie-nomad": {
    id: "foodie-nomad",
    name: "Foodie Nomad",
    tagline: "planning cities around the next thali",
    glyph: "UtensilsCrossed",
  },
  "slow-wellness-seeker": {
    id: "slow-wellness-seeker",
    name: "Slow Wellness Seeker",
    tagline: "unhurried mornings, one spa afternoon too many",
    glyph: "Flower2",
  },
  "balanced-explorer": {
    id: "balanced-explorer",
    name: "Balanced Rajasthan Explorer",
    tagline: "a bit of everything, weighted toward what you love most",
    glyph: "Compass",
  },
};

const NEUTRAL = 5;

export interface TasteInputs {
  iconicOffbeat: number;
  luxuryAuthenticity: number;
  crowdTolerance: number;
  guidedIndependent: number;
  pace: "relaxed" | "balanced" | "packed";
  interestWeights: Record<string, number>;
}

/** Extracts taste inputs from a (possibly very sparse) TravellerProfile, with sensible neutral defaults for anything unknown — so the function stays total. */
export function tasteInputsFromProfile(profile: TravellerProfile | null | undefined): TasteInputs {
  const taste = profile?.taste;
  return {
    iconicOffbeat: taste?.iconic_offbeat_dial?.value ?? NEUTRAL,
    luxuryAuthenticity: taste?.luxury_authenticity_dial?.value ?? NEUTRAL,
    crowdTolerance: taste?.crowd_tolerance?.value ?? NEUTRAL,
    guidedIndependent: taste?.guided_independent?.value ?? NEUTRAL,
    pace: taste?.pace?.value ?? "balanced",
    interestWeights: taste?.interest_weights?.value ?? {},
  };
}

/** Top-N interest tags by weight, descending; ties broken alphabetically for determinism (never dict/set-iteration order). */
export function topInterests(weights: Record<string, number>, n = 3): string[] {
  return Object.entries(weights)
    .sort(([tagA, a], [tagB, b]) => b - a || tagA.localeCompare(tagB))
    .slice(0, n)
    .map(([tag]) => tag);
}

function topInterest(weights: Record<string, number>): string | null {
  return topInterests(weights, 1)[0] ?? null;
}

/**
 * Interest tags — must match `Interest` in shared/schemas/TravellerProfile.schema.json
 * (`app/models/traveller.py`'s enum) exactly, since `interest_weights` values
 * are validated against it server-side. Rules below key off these, not
 * abbreviated forms.
 */
export function computeArchetype(profile: TravellerProfile | null | undefined): Archetype {
  const t = tasteInputsFromProfile(profile);
  const top = topInterest(t.interestWeights);

  if (t.pace === "relaxed" && top === "food" && t.luxuryAuthenticity >= 4 && t.iconicOffbeat <= 6) {
    return ARCHETYPES["slow-burn-romantic"];
  }
  if (t.luxuryAuthenticity <= 3 && t.iconicOffbeat <= 3) {
    return ARCHETYPES["palace-purist"];
  }
  if (top === "desert_dunes" && t.iconicOffbeat >= 7) {
    return ARCHETYPES["dune-wanderer"];
  }
  if (top === "forts_palaces" && t.iconicOffbeat <= 4) {
    return ARCHETYPES["fort-devotee"];
  }
  if (top === "crafts_textiles" && t.guidedIndependent >= 6) {
    return ARCHETYPES["craft-hunter"];
  }
  if (top === "wildlife") {
    return ARCHETYPES["wildlife-tracker"];
  }
  if (top === "spirituality_temples" && t.crowdTolerance >= 6) {
    return ARCHETYPES["festival-chaser"];
  }
  if (t.iconicOffbeat >= 8) {
    return ARCHETYPES["offbeat-purist"];
  }
  if (t.pace === "packed" && t.iconicOffbeat <= 5) {
    return ARCHETYPES["iconic-completionist"];
  }
  if (top === "food") {
    return ARCHETYPES["foodie-nomad"];
  }
  if (t.pace === "relaxed" && (top === "wellness" || top === "spirituality_temples")) {
    return ARCHETYPES["slow-wellness-seeker"];
  }
  return ARCHETYPES["balanced-explorer"];
}

/** lucide-react icon names for known interest tags — falls back to a generic glyph for any tag not in this list (e.g. a new KB domain added later). */
const INTEREST_GLYPHS: Record<string, string> = {
  forts_palaces: "Landmark",
  desert_dunes: "Sunset",
  wildlife: "PawPrint",
  food: "UtensilsCrossed",
  crafts_textiles: "Scissors",
  spirituality_temples: "Flower2",
  architecture_stepwells: "Building2",
  photography: "Camera",
  nightlife: "Moon",
  wellness: "HeartPulse",
  rural_life: "Wheat",
};

/** Human-readable label for an interest tag, e.g. "forts_palaces" → "Forts & palaces". */
export function interestLabel(tag: string): string {
  const overrides: Record<string, string> = {
    forts_palaces: "Forts & palaces",
    desert_dunes: "Desert & dunes",
    crafts_textiles: "Crafts & textiles",
    spirituality_temples: "Spirituality & temples",
    architecture_stepwells: "Architecture & stepwells",
    rural_life: "Rural life",
  };
  return overrides[tag] ?? tag.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function glyphForInterest(tag: string): string {
  return INTEREST_GLYPHS[tag] ?? "Sparkle";
}

export interface DialReading {
  key: "iconic_offbeat" | "luxury_authenticity" | "crowd_tolerance" | "guided_independent";
  label: string;
  poleZeroLabel: string;
  poleTenLabel: string;
  value: number;
}

/** The two dials furthest from neutral (5) — "the two most distinctive dials visualized" (phase-7 §4.5). Ties broken by a fixed key order for determinism. */
export function mostDistinctiveDials(t: TasteInputs, n = 2): DialReading[] {
  const all: DialReading[] = [
    { key: "iconic_offbeat", label: "Iconic ↔ Offbeat", poleZeroLabel: "Iconic", poleTenLabel: "Offbeat", value: t.iconicOffbeat },
    {
      key: "luxury_authenticity",
      label: "Luxury ↔ Authenticity",
      poleZeroLabel: "Luxury",
      poleTenLabel: "Authenticity",
      value: t.luxuryAuthenticity,
    },
    { key: "crowd_tolerance", label: "Crowd tolerance", poleZeroLabel: "Avoids crowds", poleTenLabel: "Loves buzz", value: t.crowdTolerance },
    {
      key: "guided_independent",
      label: "Guided ↔ Independent",
      poleZeroLabel: "Guided",
      poleTenLabel: "Independent",
      value: t.guidedIndependent,
    },
  ];
  return all
    .map((d, i) => ({ d, distance: Math.abs(d.value - NEUTRAL), order: i }))
    .sort((a, b) => b.distance - a.distance || a.order - b.order)
    .slice(0, n)
    .map((x) => x.d);
}
