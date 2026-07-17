"""Companion to capture_demo_payloads.py -- authors real, grounded responses
for whatever's in the latest /tmp/demo_payloads_<target>.json dump. Re-run
capture_demo_payloads.py with an expanding `replay_agents` set (intent ->
+clarify -> +route_search,itinerary) between authoring passes, since each
agent's payload can depend on an upstream agent's *actual* authored content
(e.g. clarify's slot selection depends on what intent really extracted).
"""

import json
import sys
from pathlib import Path

from app.llm.fixtures import FixtureStore
from app.llm.tokens import estimate_tokens
from app.models.traveller import (
    BudgetStyle,
    Provenance,
    Slot,
    TravellerProfile,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "llm"

FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."


def _author_intent(payload: dict) -> dict:
    profile = TravellerProfile()
    if payload["message"] == FIRST_MESSAGE:
        profile.fundamentals.trip_duration = Slot(value=5, status=Provenance.explicit)
        profile.budget.budget_style = Slot(value=BudgetStyle.mid_range, status=Provenance.explicit)
        profile.party.special_occasion = Slot(value="romantic getaway", status=Provenance.inferred, confidence=0.75)
    else:
        # "We have dates: 10-15 Dec." -- only the new information; merge_profiles
        # (pure code) carries forward everything already known from round 1.
        profile.fundamentals.travel_dates = Slot(value="10-15 Dec", status=Provenance.explicit)
    return json.loads(profile.model_dump_json())


def _author_clarify(payload: dict) -> dict:
    templates = {
        "fundamentals.travel_dates": ("When are you thinking of travelling?", ["Flexible", "I have exact dates"]),
        "fundamentals.trip_duration": ("How many days did you have in mind?", ["3-4 days", "5-7 days", "8+ days"]),
        "party.group_composition": ("Who's coming along?", ["Just the two of us", "With family", "Solo"]),
        "party.mobility": ("Any mobility needs we should plan around?", ["None", "Limited stairs/walking"]),
        "budget.total_budget": ("What's your total budget for the trip?", ["Under Rs 50k", "Rs 50k-1L", "Rs 1L+"]),
        "party.dietary": ("Any dietary needs?", ["No restrictions", "Vegetarian", "Jain", "Vegan"]),
        "budget.budget_style": ("What's your budget style?", ["backpacker", "mid_range", "premium", "luxury"]),
    }
    questions = []
    for slot in payload["slots"]:
        path = slot["slot_path"]
        if slot.get("tension_description"):
            text, opts = slot["tension_description"], ["You decide"]
        else:
            text, opts = templates.get(path, (f"Can you tell us about {path.split('.')[-1].replace('_', ' ')}?", []))
        questions.append({"slot_path": path, "text": text, "quick_options": slot["suggested_quick_options"] or opts})
    return {"questions": questions}


def _reasons_to_prose(reasons: list[str]) -> str:
    parts = []
    for r in reasons:
        if r.startswith("heat_rule:outdoor"):
            parts.append("scheduled in the cooler morning/evening window to avoid the midday heat")
        elif r.startswith("heat_rule:indoor"):
            parts.append("an indoor stop that works fine through the hot midday hours")
        elif r.startswith("crowd_averse"):
            parts.append("placed right at opening, ahead of the crowds")
        elif r.startswith("golden_hour:sunrise"):
            parts.append("timed for sunrise light")
        elif r.startswith("golden_hour:sunset"):
            parts.append("timed for sunset light")
        elif r.startswith("pace_cap"):
            parts.append("one of today's main stops")
        elif r.startswith("recovery_morning"):
            parts.append("kept deliberately light after a full day before")
        elif r.startswith("protected_free_block"):
            parts.append("left open on purpose -- no need to fill every hour")
    return "; ".join(parts) if parts else "fits naturally into today's flow"


def _author_justify(payload: dict) -> dict:
    candidates = payload["candidates"]
    rejected = payload["rejected_cities"]
    winner = candidates[0]
    cities = winner["city_sequence"]
    nights = winner["nights_per_city"]
    nights_desc = ", ".join(f"{n} night{'s' if n != 1 else ''} in {c}" for c, n in zip(cities, [nights.get(c, 0) for c in cities], strict=True))
    why = (
        f"This circuit -- {' then '.join(cities)} -- came out on top with a taste-fit score of "
        f"{winner['taste_fit_score']:.2f} against {winner['total_road_hours']:.1f} total hours on the road "
        f"(backtrack penalty {winner['backtrack_penalty']:.2f}, fatigue penalty {winner['fatigue_penalty']:.2f}). "
        f"The nights break down as {nights_desc}, giving each city enough time to breathe without wasting days on the highway."
    )
    rejected_lines = [f"{r['city']}: {r['reason']}" for r in rejected]
    return {"chosen_candidate_id": winner["candidate_id"], "why": why, "rejected": rejected_lines}


def _author_narrate(payload: dict) -> dict:
    days_out = []
    for day in payload["days"]:
        activities = day["activities"]
        real = [a for a in activities if not a["is_free_block"]]
        names = [a["name"] for a in real]
        if day["is_recovery"]:
            theme = "A gentler recovery morning"
        elif len(names) >= 2:
            theme = f"{names[0]} and {names[-1]}"
        elif names:
            theme = names[0]
        else:
            theme = "An open day"

        sentences = [f"Day {day['day_number']} in {day['city']} is built around {', '.join(names) if names else 'free time to explore at your own pace'}."]
        if day["is_recovery"]:
            sentences.append("After yesterday's full day, today is intentionally lighter to keep the trip's pace sustainable.")
        activity_rationales = {}
        for a in real:
            prose = _reasons_to_prose(a["reasons"])
            activity_rationales[a["name"]] = f"{a['name'].strip()} is {prose}."
            sentences.append(f"{a['name']} at {a['start_time']} is {prose}.")
        rationale = " ".join(sentences)
        days_out.append({"day_number": day["day_number"], "theme": theme, "rationale": rationale, "activity_rationales": activity_rationales})
    return {"days": days_out}


def _author_compose(payload: dict) -> dict:
    cities = payload["city_sequence"]
    if not cities:
        return {
            "trip_theme": "A personalized Rajasthan journey, details still coming together.",
            "best_single_decision": "Keeping your options open until the route is finalized.",
            "reasoning_intro": "Here's the thinking behind this plan so far.",
        }
    nights = payload["nights_per_city"]
    nights_desc = ", ".join(f"{n} night{'s' if n != 1 else ''} in {c}" for c, n in zip(cities, nights, strict=True))
    return {
        "trip_theme": f"A {sum(nights)}-day journey through {', '.join(cities)}, paced around {nights_desc}.",
        "best_single_decision": f"Sequencing {' then '.join(cities)} in this order" if len(cities) > 1 else f"Anchoring the trip on {cities[0]}",
        "reasoning_intro": f"Here's the thinking behind this route -- {len(cities)} {'city' if len(cities) == 1 else 'cities'} shaped by what you told us.",
    }


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "empty"
    payloads = json.load(open(f"/tmp/demo_payloads_{target}.json"))
    store = FixtureStore(FIXTURES_DIR)
    authored = 0

    for entry in payloads:
        agent, payload = entry["agent"], entry["payload"]
        if agent == "intent":
            response = _author_intent(payload)
        elif agent == "clarify":
            response = _author_clarify(payload)
        elif agent == "route_search":
            response = _author_justify(payload)
        elif agent == "itinerary":
            response = _author_narrate(payload)
        elif agent == "compose":
            response = _author_compose(payload)
        else:
            continue  # stays/transport/food/experiences/budget_reconcile/critic/verify already have valid Phase 3 fixtures

        prompt_tokens = estimate_tokens(json.dumps(payload))
        completion_tokens = estimate_tokens(json.dumps(response))
        store.save(
            agent, entry["key"],
            {"response": response, "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens, "model": "llama-3.3-70b-versatile"},
        )
        authored += 1
        print(f"authored {agent}/{entry['prompt_id']} -> {entry['key'][:16]}...")

    print(f"\n{authored} fixtures written.")


main()
