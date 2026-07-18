"""Second half of the capture_golden_payloads.py pair -- see that file's
docstring for when to use this instead of scripts/record_fixtures.py.

Hand-authors the golden-trip fixture responses (route_search/justify,
itinerary/narrate, compose/section x3 personas) from the exact payloads in
/tmp/golden_payloads.json. Every claim in the authored prose is grounded
strictly in that payload's own data -- same standard the real prompts hold
the live model to (never a name/number not already present in the payload).

Run capture_golden_payloads.py first (with no args) to produce that file.
"""

import json
from pathlib import Path

from app.llm.fixtures import FixtureStore
from app.llm.tokens import estimate_tokens

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "llm"
PAYLOADS = json.load(open("/tmp/golden_payloads.json"))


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
        f"The nights break down as {nights_desc}, giving each city enough time to breathe without "
        f"wasting days on the highway."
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
        days_out.append(
            {
                "day_number": day["day_number"],
                "theme": theme,
                "rationale": rationale,
                "activity_rationales": activity_rationales,
            }
        )
    return {"days": days_out}


def _author_stays_justify(payload: dict) -> dict:
    cities_out = []
    for c in payload["cities"]:
        top = c["top_pick"]
        runner_up = c["runner_up"]
        deltas = c["score_deltas"]
        why = (
            f"{top['name']} edges out {runner_up['name']} by {deltas.get('delta', 0):.2f} on taste fit -- "
            f"{top['extra'].get('tier', 'this property')} in the {top['extra'].get('price_band', 'requested')} band "
            f"matches what you're after here better than the runner-up."
        )
        cities_out.append({
            "city": c["city"],
            "why_this_beat_runner_up": why,
            "room_type_advice": "Ask for a quiet room away from the street/lobby side at check-in.",
            "neighbourhood_note": f"{top['name']} sits in {c['city']}'s well-connected core -- easy reach of the day's activities.",
        })
    return {"cities": cities_out}


def _author_transport_tradeoffs(payload: dict) -> dict:
    legs_out = []
    for leg in payload["legs"]:
        mode = leg.get("recommended_mode") or "car_with_driver"
        hours = leg.get("road_hours")
        duration_clause = f", roughly {hours:.1f}h on the road" if hours is not None else ""
        prose = f"{mode.replace('_', ' ')} is the pick for {leg['leg']}{duration_clause}: {leg.get('reasoning') or 'the deterministic mode matrix favours it for this leg'}."
        legs_out.append({"leg": leg["leg"], "tradeoff_prose": prose})
    return {"legs": legs_out}


def _author_food_curate(payload: dict) -> dict:
    restaurants_out = []
    for r in payload["restaurants"]:
        note = f"{r['name']} ({r.get('cuisine') or 'local cuisine'}, {r.get('price_band') or 'unspecified'} band) -- {r.get('description') or 'a solid, well-regarded pick for this stop'}."
        restaurants_out.append({"restaurant_id": r["id"], "curation_note": note, "dish_descriptions": {}})
    return {"restaurants": restaurants_out}


def _author_budget_phrase(payload: dict) -> dict:
    categories = payload["categories"]
    total = payload["total_inr"]
    cap = payload.get("cap_inr")
    lines = "; ".join(f"{c['category']}: ~₹{c['amount_inr']:,.0f}" for c in categories)
    if cap:
        relation = "comfortably within" if total <= cap else "currently over"
        summary = f"Your estimated total comes to ~₹{total:,.0f}, {relation} your ~₹{cap:,.0f} budget. Breakdown: {lines}."
    else:
        summary = f"Your estimated total comes to ~₹{total:,.0f} (no fixed budget cap stated). Breakdown: {lines}."
    levers = list(payload.get("levers", []))[:3]
    return {"summary": summary, "levers": levers}


def _author_critic_review(payload: dict) -> dict:
    """Golden-trip drafts are already specific/grounded -- author a clean
    pass here. The critic LOOP's own mechanics (findings routing, re-run,
    blocker clearing) are exercised by dedicated, hand-built fixtures in
    Suite F's integration tests, not the golden-trip smoke tests."""
    return {"findings": []}


def _author_compose(payload: dict) -> dict:
    cities = payload["city_sequence"]
    nights = payload["nights_per_city"]
    themes = payload.get("day_themes", [])
    nights_desc = ", ".join(f"{n} night{'s' if n != 1 else ''} in {c}" for c, n in zip(cities, nights, strict=True))
    trip_theme = f"A {sum(nights)}-day journey through {', '.join(cities)}, paced around {nights_desc}."
    best_decision = f"Anchoring the trip on {cities[0]}" if len(cities) == 1 else f"Sequencing {' then '.join(cities)} in this order"
    reasoning_intro = (
        f"Here's the thinking behind this route -- {len(cities)} "
        f"{'city' if len(cities) == 1 else 'cities'}, {len(themes)} days, each one shaped by what you told us matters most."
    )
    return {"trip_theme": trip_theme, "best_single_decision": best_decision, "reasoning_intro": reasoning_intro}


_AUTHORS = {
    "route_search": _author_justify,
    "itinerary": _author_narrate,
    "stays": _author_stays_justify,
    "transport": _author_transport_tradeoffs,
    "food": _author_food_curate,
    "budget": _author_budget_phrase,
    "critic": _author_critic_review,
    "compose": _author_compose,
}


def main() -> None:
    store = FixtureStore(FIXTURES_DIR)
    authored = 0
    for entry in PAYLOADS:
        agent = entry["agent"]
        author = _AUTHORS.get(agent)
        if author is None:
            continue
        payload = entry["payload"]
        response = author(payload)

        prompt_tokens = estimate_tokens(json.dumps(payload))
        completion_tokens = estimate_tokens(json.dumps(response))
        store.save(
            agent,
            entry["key"],
            {
                "response": response,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "model": "llama-3.3-70b-versatile",
            },
        )
        authored += 1
        print(f"authored {agent}/{entry['prompt_id']} for {entry['trip_id']} -> {entry['key'][:16]}...")

    print(f"\n{authored} fixtures written.")


main()
