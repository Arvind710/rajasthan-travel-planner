import { describe, it, expect } from "vitest";
import {
  computeArchetype,
  tasteInputsFromProfile,
  topInterests,
  mostDistinctiveDials,
  glyphForInterest,
  interestLabel,
  ARCHETYPES,
} from "@/lib/archetypes";
import { GOLDEN_PROFILE } from "@/lib/fixtures/golden-profile";
import type { TravellerProfile } from "@/lib/types/traveller";

function slot<T>(value: T) {
  return { value, status: "explicit" as const, confidence: null };
}

function profileWith(overrides: Partial<{ pace: string; iconicOffbeat: number; luxuryAuth: number; crowd: number; guided: number; interests: Record<string, number> }>): TravellerProfile {
  return {
    taste: {
      interest_weights: slot(overrides.interests ?? {}),
      iconic_offbeat_dial: slot(overrides.iconicOffbeat ?? 5),
      pace: slot((overrides.pace as "relaxed" | "balanced" | "packed") ?? "balanced"),
      crowd_tolerance: slot(overrides.crowd ?? 5),
      luxury_authenticity_dial: slot(overrides.luxuryAuth ?? 5),
      guided_independent: slot(overrides.guided ?? 5),
    },
  } as TravellerProfile;
}

describe("computeArchetype — determinism (phase-7 §4.5: no randomness, no LLM call)", () => {
  it("is a pure function: identical profile → identical archetype, 50 runs", () => {
    const results = new Set<string>();
    for (let i = 0; i < 50; i++) results.add(computeArchetype(GOLDEN_PROFILE).id);
    expect(results.size).toBe(1);
  });

  it("is total: null/undefined/empty profiles all resolve to a valid archetype without throwing", () => {
    expect(() => computeArchetype(null)).not.toThrow();
    expect(() => computeArchetype(undefined)).not.toThrow();
    expect(() => computeArchetype({} as TravellerProfile)).not.toThrow();
    expect(computeArchetype(null).id).toBe("balanced-explorer");
  });

  it("GOLDEN_PROFILE (top interest forts_palaces, iconic_offbeat_dial=4) resolves to Fort Devotee", () => {
    expect(computeArchetype(GOLDEN_PROFILE).id).toBe("fort-devotee");
  });
});

describe("computeArchetype — rule coverage", () => {
  it("relaxed + food-led + mid-authenticity + low-mid iconic → Slow-Burn Romantic", () => {
    const p = profileWith({ pace: "relaxed", interests: { food: 0.9 }, luxuryAuth: 6, iconicOffbeat: 3 });
    expect(computeArchetype(p).id).toBe("slow-burn-romantic");
  });

  it("very low luxury_authenticity + very low iconic_offbeat → Palace Purist", () => {
    const p = profileWith({ luxuryAuth: 1, iconicOffbeat: 1 });
    expect(computeArchetype(p).id).toBe("palace-purist");
  });

  it("desert_dunes top interest + high offbeat → Dune Wanderer", () => {
    const p = profileWith({ interests: { desert_dunes: 0.9 }, iconicOffbeat: 9 });
    expect(computeArchetype(p).id).toBe("dune-wanderer");
  });

  it("crafts_textiles top interest + high guided_independent → Craft Hunter", () => {
    const p = profileWith({ interests: { crafts_textiles: 0.9 }, guided: 8 });
    expect(computeArchetype(p).id).toBe("craft-hunter");
  });

  it("wildlife top interest → Wildlife Tracker", () => {
    const p = profileWith({ interests: { wildlife: 0.9 } });
    expect(computeArchetype(p).id).toBe("wildlife-tracker");
  });

  it("spirituality_temples top interest + high crowd tolerance → Festival Chaser", () => {
    const p = profileWith({ interests: { spirituality_temples: 0.9 }, crowd: 8 });
    expect(computeArchetype(p).id).toBe("festival-chaser");
  });

  it("iconic_offbeat_dial >= 8 alone (no strong top interest) → Offbeat Purist", () => {
    const p = profileWith({ iconicOffbeat: 9 });
    expect(computeArchetype(p).id).toBe("offbeat-purist");
  });

  it("packed pace + low-mid iconic_offbeat → Iconic-Circuit Completionist", () => {
    const p = profileWith({ pace: "packed", iconicOffbeat: 2 });
    expect(computeArchetype(p).id).toBe("iconic-completionist");
  });

  it("food top interest (no other qualifying rule) → Foodie Nomad", () => {
    const p = profileWith({ interests: { food: 0.9 }, pace: "balanced", luxuryAuth: 1, iconicOffbeat: 5 });
    expect(computeArchetype(p).id).toBe("foodie-nomad");
  });

  it("relaxed + wellness top interest → Slow Wellness Seeker", () => {
    const p = profileWith({ pace: "relaxed", interests: { wellness: 0.9 } });
    expect(computeArchetype(p).id).toBe("slow-wellness-seeker");
  });

  it("no strong signal → Balanced Rajasthan Explorer (the total fallback)", () => {
    const p = profileWith({});
    expect(computeArchetype(p).id).toBe("balanced-explorer");
  });

  it("the archetype table has exactly the ~12 entries phase-7 §4.5 calls for, and every id above resolves against it", () => {
    const ids = new Set(Object.keys(ARCHETYPES));
    expect(ids.size).toBe(12);
    for (const id of Object.keys(ARCHETYPES)) expect(ARCHETYPES[id].id).toBe(id);
  });
});

describe("topInterests — deterministic ordering", () => {
  it("sorts by weight descending", () => {
    expect(topInterests({ food: 0.5, forts_palaces: 0.9, crafts_textiles: 0.2 })).toEqual(["forts_palaces", "food", "crafts_textiles"]);
  });

  it("breaks ties alphabetically, never by insertion/iteration order", () => {
    expect(topInterests({ wellness: 0.5, crafts_textiles: 0.5 }, 2)).toEqual(["crafts_textiles", "wellness"]);
  });

  it("respects the requested count", () => {
    expect(topInterests({ a: 1, b: 2, c: 3, d: 4 }, 2)).toHaveLength(2);
  });
});

describe("mostDistinctiveDials", () => {
  it("picks the two dials furthest from neutral (5)", () => {
    const t = tasteInputsFromProfile(profileWith({ iconicOffbeat: 9, luxuryAuth: 5, crowd: 6, guided: 5 }));
    const dials = mostDistinctiveDials(t, 2);
    expect(dials.map((d) => d.key)).toEqual(["iconic_offbeat", "crowd_tolerance"]);
  });

  it("breaks equal-distance ties by a fixed key order (deterministic, not dict-iteration-order dependent)", () => {
    const t = tasteInputsFromProfile(profileWith({ iconicOffbeat: 8, luxuryAuth: 2, crowd: 5, guided: 5 }));
    const dials = mostDistinctiveDials(t, 2);
    expect(dials).toHaveLength(2);
    // Re-running with the same input must produce the same order every time.
    const dialsAgain = mostDistinctiveDials(tasteInputsFromProfile(profileWith({ iconicOffbeat: 8, luxuryAuth: 2, crowd: 5, guided: 5 })), 2);
    expect(dials.map((d) => d.key)).toEqual(dialsAgain.map((d) => d.key));
  });
});

describe("glyphForInterest / interestLabel", () => {
  it("returns a known glyph for a real interest tag", () => {
    expect(glyphForInterest("forts_palaces")).toBe("Landmark");
  });

  it("falls back to a generic glyph for an unrecognized tag (a future KB domain)", () => {
    expect(glyphForInterest("some_future_domain")).toBe("Sparkle");
  });

  it("humanizes an unrecognized tag for its label rather than dropping it", () => {
    expect(interestLabel("some_future_domain")).toBe("Some future domain");
  });

  it("uses curated copy for known tags", () => {
    expect(interestLabel("forts_palaces")).toBe("Forts & palaces");
  });
});
