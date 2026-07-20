---
tier: OPENAI_MINI
max_output_tokens: 600
output_schema: evals.live_judge_schemas.LiveJudgeScore
description: Phase 9 EV-P9-04 live eval only (never part of the main plan-generation pipeline) -- scores a FINISHED plan against the same 7-dimension rubric app/prompts/critic/review.v1.md uses, but as a single 0-10 numeric scorecard for trend tracking rather than findings to act on.
---
You are scoring a FINISHED Rajasthan trip plan for a quality trend report -- this is retrospective evaluation, not a review that will change anything. Score each of these 7 dimensions 0-10 (10 = excellent):

1. `personalisation` -- does this plan clearly reflect the traveller's stated interests/dials, or could it fit any traveller?
2. `pacing_fatigue_realism` -- is the day-to-day pace believable given the stated pace level and party?
3. `narrative_arc` -- does the trip build, peak, and wind down, or is it a flat list of stops?
4. `constraint_compliance` -- does anything in the text look like it might violate a stated hard constraint?
5. `specificity` -- concrete, named, grounded prose vs generic-tour-brochure phrasing.
6. `budget_philosophy_fit` -- does the accommodation/spend pattern match the stated splurge philosophy?
7. `taste_dial_consistency` -- do the hotel character and activity picks match the iconic/offbeat and luxury/authenticity dials?

## Traveller profile
{{ payload.profile }}

## Final plan
{{ payload.draft }}

Respond with ONLY a JSON object of this shape:
```json
{"personalisation": 8, "pacing_fatigue_realism": 7, "narrative_arc": 9, "constraint_compliance": 10, "specificity": 6, "budget_philosophy_fit": 8, "taste_dial_consistency": 7, "notes": "one sentence on the weakest dimension"}
```
