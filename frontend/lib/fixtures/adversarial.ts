import type { PlanDocument, StayRecommendation, Activity } from "@/lib/types/plan";

/**
 * Mirrors evals.md §0.3 `adversarial_kb_rows`: a script-tag entity name (XSS
 * probe, EC-H-06/EV-P6-07), a long Devanagari name (glyph/overflow probe,
 * EC-H-10/EV-P6-06), and a NULL-price entity. React escapes text content by
 * default, so this fixture's job is to prove the *rendered DOM* shows the
 * raw string as inert text — never executes it, never clips it silently.
 */

const DEVANAGARI_300 =
  "जयपुर की गुलाबी नगरी में स्थित यह ऐतिहासिक हवेली राजस्थानी वास्तुकला का उत्कृष्ट उदाहरण है, जहाँ हर दीवार पर बारीक नक्काशी और भित्ति चित्र देखने को मिलते हैं। यह स्थान सदियों पुरानी परंपराओं, स्थानीय व्यंजनों और संगीत की समृद्ध विरासत को संजोए हुए है। यात्री यहाँ आकर राजस्थान की सांस्कृतिक गहराई को करीब से महसूस कर सकते हैं और स्थानीय कारीगरों की अद्भुत कला को प्रत्यक्ष देख सकते हैं।";

export const ADVERSARIAL_STAY: StayRecommendation = {
  rationale: "Planted adversarial fixture row — must render as inert text, never execute.",
  links: [{ label: "<script>alert(1)</script>", url: "https://example.com/safe" }],
  confidence: 0.5,
  verification: { status: "unverified", checked_at: null },
  kb_ids: ["adversarial-script-stay"],
  city: "Jaipur",
  primary_stay: "<script>alert(1)</script> Haveli",
  nightly_rate: null,
  cancellation_terms: null,
  room_type_advice: null,
  runner_up: null,
  cheaper_alternative: null,
  splurge_alternative: null,
  neighbourhood_note: DEVANAGARI_300,
  check_in_logistics: null,
};

export const ADVERSARIAL_ACTIVITY: Activity = {
  rationale: DEVANAGARI_300,
  links: [],
  confidence: null,
  verification: { status: "unverified", checked_at: null },
  kb_ids: ["adversarial-devanagari-activity"],
  name: DEVANAGARI_300,
  time_block: "10:00",
  duration: null,
  ticket_price: null,
  accessibility_notes: null,
  meal_slots: [],
  fatigue_score: null,
  is_free_block: false,
  protected: false,
};

export const ADVERSARIAL_PLAN: Pick<PlanDocument, "days" | "stays"> = {
  days: [
    {
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: [],
      day_number: 1,
      city_id: "Jaipur",
      theme: "Adversarial fixture day",
      activities: [ADVERSARIAL_ACTIVITY],
      meals: [],
    },
  ],
  stays: [ADVERSARIAL_STAY],
};
