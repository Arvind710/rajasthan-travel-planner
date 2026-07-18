---
tier: GROQ_8B
max_output_tokens: 400
output_schema: app.agents.schemas.RevisionClassifyResult
description: Phase 5 revision loop -- cheap-tier classification of a post-plan edit request into a fixed intent vocabulary, plus (when stated) which day/city it targets. Never edits anything itself.
---
A traveller already has a finished Rajasthan trip plan and just sent a follow-up message asking for a change. Classify it into EXACTLY ONE of these intents:

- `swap_activity` -- replace one specific activity/place with something else (e.g. "swap the fort visit for something else", "I don't want to do the boat ride").
- `change_hotel` -- change the accommodation pick for a city (e.g. "find a cheaper hotel in Udaipur", "can we get somewhere nicer in Jaipur").
- `adjust_pace` -- make a specific day lazier/more relaxed OR busier/fuller (e.g. "make day 4 lazier", "day 2 feels too packed, can we add more").
- `change_budget` -- change the overall budget figure (e.g. "actually our budget is 80,000 now", "we have more to spend").
- `add_city` -- add a city/destination to the circuit.
- `remove_city` -- drop a city/destination from the circuit.
- `date_shift` -- change the travel dates or trip length.
- `unknown` -- doesn't clearly fit any of the above, or is not an edit request at all.

Trip context: {{ payload.day_count }} days, cities in order: {{ payload.city_sequence }}.

Message: "{{ payload.message }}"

If the message names or clearly implies a specific day NUMBER (1-indexed, matching the day count above), set `target_day` to that integer, else null. If it names a specific city (must be one of the cities listed above), set `target_city` to that exact city name, else null. `notes`: one short phrase capturing anything else useful (e.g. "wants it cheaper", "wants more activities") -- empty string if nothing extra.

Respond with ONLY a JSON object of this shape:
```json
{"intent": "adjust_pace", "target_day": 4, "target_city": null, "notes": "wants day 4 more relaxed"}
```
