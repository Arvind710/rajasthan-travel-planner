/**
 * Landing-screen persona quick-tap chips (problem-statement §4 "Target
 * Users") and rotating prompt placeholders (§6.1's worked example, extended
 * to 4–5 in the same register — real trip-planning asks, not marketing
 * copy). Chips *append* starter text to whatever the user has already
 * typed, never replace it (phase-7 §4.1).
 */

export interface PersonaChip {
  id: string;
  label: string;
  starterText: string;
}

export const PERSONA_CHIPS: PersonaChip[] = [
  {
    id: "international-first-timer",
    label: "First time in India",
    starterText: "This is our first trip to India and we're a little anxious about logistics and food safety.",
  },
  {
    id: "domestic-weekender",
    label: "Quick weekend trip",
    starterText: "We're doing a quick long weekend from Delhi and want efficient routing, not a rushed slog.",
  },
  {
    id: "honeymoon-couple",
    label: "Honeymoon / anniversary",
    starterText: "We're celebrating our honeymoon and want a romantic, unhurried trip with one real splurge night.",
  },
  {
    id: "multigen-family",
    label: "Family, kids + grandparents",
    starterText: "We're travelling with young kids and grandparents, so we need low-fatigue pacing and easy logistics.",
  },
  {
    id: "backpacker-solo",
    label: "Solo, budget-tight",
    starterText: "I'm travelling solo on a tight budget and want offbeat spots, hostels, and safety-first advice.",
  },
  {
    id: "photography-culture",
    label: "Photography & culture",
    starterText: "I'm a photography enthusiast chasing golden-hour shots, festivals, and artisan crafts.",
  },
  {
    id: "luxury",
    label: "Luxury, no compromises",
    starterText: "We want a top-tier luxury trip — palace hotels, private guides, seamless logistics.",
  },
];

/** Rotating placeholder examples — real worked asks in the register of problem-statement §6.1's example, cycled every 4s (paused on focus). */
export const ROTATING_PLACEHOLDERS: string[] = [
  "We're two couples in our 30s, foodies, 8 days in late November, we hate rushing, budget around ₹60k per person without flights, one of us can't handle spicy food.",
  "Solo female traveller, 10 days in January, love forts and street food, budget backpacker but happy to splurge once on a palace hotel.",
  "Family of five — two kids under 10, two grandparents — 6 days over Diwali, need wheelchair-friendly stays and short drives.",
  "Honeymoon trip, 5 nights, budget flexible, we want lake views, private dinners, and zero rushing between cities.",
  "Photography trip for one, 7 days around the Pushkar Camel Fair, chasing golden-hour shots and village life.",
];
