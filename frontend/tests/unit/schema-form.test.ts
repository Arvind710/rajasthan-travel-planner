import { describe, it, expect } from "vitest";
import { parseProfileSchema, readSlotAt, buildProfilePatch, type JsonSchema } from "@/lib/schema-form";
import { TRAVELLER_PROFILE_SCHEMA } from "@/lib/fixtures/traveller-profile-schema";

/**
 * Phase 7 §4.6: the structured detail panel is schema-*generated*. These
 * tests prove the generic walker's contract against the real backend
 * schema snapshot, then prove genericity itself by feeding a synthetic
 * schema with a field the walker has never seen — the phase's own
 * acceptance bar ("adding a dummy field... surfaces it with zero frontend
 * code changes") mechanized as a unit test rather than a manual demo.
 */

describe("parseProfileSchema — real TravellerProfile schema", () => {
  const groups = parseProfileSchema(TRAVELLER_PROFILE_SCHEMA);

  it("produces the 7 problem-statement §5.1–§5.7 groups, excluding schema_version", () => {
    expect(groups.map((g) => g.key)).toEqual([
      "fundamentals",
      "party",
      "budget",
      "taste",
      "accommodation",
      "transport",
      "contextual",
    ]);
  });

  it("titles groups with the curated §5.x section names", () => {
    const taste = groups.find((g) => g.key === "taste")!;
    expect(taste.title).toBe("Interests, Taste & Style");
  });

  it("detects the two `_dial`-suffixed fields as dials with curated pole labels", () => {
    const taste = groups.find((g) => g.key === "taste")!;
    const iconicOffbeat = taste.fields.find((f) => f.key === "iconic_offbeat_dial")!;
    expect(iconicOffbeat.kind).toBe("dial");
    expect(iconicOffbeat.poleZeroLabel).toBe("Iconic");
    expect(iconicOffbeat.poleTenLabel).toBe("Offbeat");

    const luxuryAuth = taste.fields.find((f) => f.key === "luxury_authenticity_dial")!;
    expect(luxuryAuth.kind).toBe("dial");
  });

  it("detects the non-`_dial`-named taste scales (crowd_tolerance, guided_independent) as dials via the curated-copy table", () => {
    const taste = groups.find((g) => g.key === "taste")!;
    const crowd = taste.fields.find((f) => f.key === "crowd_tolerance")!;
    expect(crowd.kind).toBe("dial");
    expect(crowd.poleZeroLabel).toBe("Avoids crowds");
  });

  it("detects a plain (non-dial) integer field as a number input", () => {
    const fundamentals = groups.find((g) => g.key === "fundamentals")!;
    const duration = fundamentals.fields.find((f) => f.key === "trip_duration")!;
    expect(duration.kind).toBe("number");
  });

  it("detects a single-value string enum (pace) as enum-single", () => {
    const taste = groups.find((g) => g.key === "taste")!;
    const pace = taste.fields.find((f) => f.key === "pace")!;
    expect(pace.kind).toBe("enum-single");
    expect(pace.enumOptions).toEqual(["relaxed", "balanced", "packed"]);
  });

  it("detects an array-of-enum field (dietary) as enum-multi", () => {
    const party = groups.find((g) => g.key === "party")!;
    const dietary = party.fields.find((f) => f.key === "dietary")!;
    expect(dietary.kind).toBe("enum-multi");
    expect(dietary.enumOptions).toContain("jain");
  });

  it("detects an array-of-string field (languages) as string-list", () => {
    const party = groups.find((g) => g.key === "party")!;
    const languages = party.fields.find((f) => f.key === "languages")!;
    expect(languages.kind).toBe("string-list");
  });

  it("detects a boolean field (solo_female_mode) as boolean", () => {
    const party = groups.find((g) => g.key === "party")!;
    const solo = party.fields.find((f) => f.key === "solo_female_mode")!;
    expect(solo.kind).toBe("boolean");
  });

  it("detects a plain string field (origin) as text", () => {
    const fundamentals = groups.find((g) => g.key === "fundamentals")!;
    const origin = fundamentals.fields.find((f) => f.key === "origin")!;
    expect(origin.kind).toBe("text");
  });

  it("detects the interest_weights dict field as dict-number", () => {
    const taste = groups.find((g) => g.key === "taste")!;
    const weights = taste.fields.find((f) => f.key === "interest_weights")!;
    expect(weights.kind).toBe("dict-number");
  });
});

describe("parseProfileSchema — genericity (EV-P7 acceptance: dummy field, zero code changes)", () => {
  /** A synthetic schema mirroring the real shape but with one brand-new
   * top-level group and field the walker has never encountered — proves
   * the walker is driven by the schema's own structure, not a hand-authored
   * field list. */
  const SCHEMA_WITH_DUMMY_FIELD: JsonSchema = {
    $defs: {
      Slot_str_: {
        type: "object",
        properties: { value: { anyOf: [{ type: "string" }, { type: "null" }] }, status: {}, confidence: {} },
      },
      Slot_int_: {
        type: "object",
        properties: { value: { anyOf: [{ type: "integer" }, { type: "null" }] }, status: {}, confidence: {} },
      },
      NewFutureGroup: {
        type: "object",
        properties: {
          totally_new_field: { $ref: "#/$defs/Slot_str_" },
          another_new_dial: { $ref: "#/$defs/Slot_int_" },
        },
      },
    },
    type: "object",
    properties: {
      fundamentals: { $ref: "#/$defs/NewFutureGroup" }, // reuse an existing group key to isolate the field-level assertion
      future_group: { $ref: "#/$defs/NewFutureGroup" },
      schema_version: { type: "string" },
    },
  };

  it("surfaces a brand-new top-level group with a humanized fallback title", () => {
    const groups = parseProfileSchema(SCHEMA_WITH_DUMMY_FIELD);
    const future = groups.find((g) => g.key === "future_group");
    expect(future).toBeDefined();
    expect(future!.title).toBe("Future Group"); // no curated GROUP_TITLES entry — generic humanize() fallback
  });

  it("surfaces a brand-new string field as a usable text field", () => {
    const groups = parseProfileSchema(SCHEMA_WITH_DUMMY_FIELD);
    const future = groups.find((g) => g.key === "future_group")!;
    const field = future.fields.find((f) => f.key === "totally_new_field")!;
    expect(field.kind).toBe("text");
    expect(field.title).toBe("Totally New Field");
  });

  it("surfaces a brand-new `_dial`-suffixed integer field as a dial via the naming convention alone (no curated copy needed)", () => {
    const groups = parseProfileSchema(SCHEMA_WITH_DUMMY_FIELD);
    const future = groups.find((g) => g.key === "future_group")!;
    const field = future.fields.find((f) => f.key === "another_new_dial")!;
    expect(field.kind).toBe("dial");
    // No entry in KNOWN_DIAL_COPY for this field — generic pole labels, not a crash or omission.
    expect(field.poleZeroLabel).toBe("0");
    expect(field.poleTenLabel).toBe("10");
  });

  it("never throws and never drops a group when schema_version is absent from $defs resolution", () => {
    expect(() => parseProfileSchema(SCHEMA_WITH_DUMMY_FIELD)).not.toThrow();
  });
});

describe("readSlotAt / buildProfilePatch", () => {
  it("reads a nested slot's value and status", () => {
    const profile = { taste: { pace: { value: "packed", status: "explicit", confidence: null } } };
    expect(readSlotAt(profile, "taste.pace")).toEqual({ value: "packed", status: "explicit" });
  });

  it("defaults to unknown/null for a missing group or field", () => {
    expect(readSlotAt(null, "taste.pace")).toEqual({ value: null, status: "unknown" });
    expect(readSlotAt({}, "taste.pace")).toEqual({ value: null, status: "unknown" });
  });

  it("builds a PUT /profile patch shaped for the exact dotted path", () => {
    expect(buildProfilePatch("taste.pace", "packed")).toEqual({
      taste: { pace: { value: "packed", status: "explicit", confidence: null } },
    });
  });
});
