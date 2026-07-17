"""Phase 4 §6 acceptance: Clarification triggers <=4 round-1 questions,
"you decide" produces defaults_applied[] notes; deterministic slot-selection
and persona-default machinery in app/agents/clarify.py, no LLM involved."""

import pytest

from app.agents.clarify import (
    apply_you_decide,
    classify_persona,
    is_you_decide,
    rank_candidates,
    seasonal_warnings,
    select_for_round,
)
from app.agents.clarify_weights import ROUND1_MAX_QUESTIONS, ROUND2_MAX_QUESTIONS
from app.models.traveller import (
    BudgetProfile,
    BudgetStyle,
    Interest,
    PartyProfile,
    Provenance,
    Slot,
    TasteProfile,
    TravellerProfile,
)
from app.orchestrator.blackboard import Tension


@pytest.mark.phase4
@pytest.mark.ec("EC-A-01")
def test_p4_maximally_vague_input_yields_at_most_4_round1_questions_incl_core_slots():
    """§6: "a deliberately vague input ('plan me Rajasthan') still yields
    <=4 round-1 questions with dates/duration/budget among them" -- a
    literal requirement, not just "some top-weighted slots"."""
    profile = TravellerProfile()  # everything unknown -- "plan me Rajasthan"
    selected = select_for_round(profile, [], round_number=1, already_asked=set())
    assert len(selected) <= ROUND1_MAX_QUESTIONS
    paths = {s.slot_path for s in selected}
    assert "fundamentals.travel_dates" in paths
    assert "fundamentals.trip_duration" in paths
    assert "budget.total_budget" in paths


@pytest.mark.phase4
@pytest.mark.ec("EC-B-06")
def test_p4_rich_explicit_input_skips_already_known_slots():
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="10-15 Dec", status=Provenance.explicit)
    profile.fundamentals.trip_duration = Slot(value=5, status=Provenance.explicit)
    profile.party.mobility = Slot(value="none", status=Provenance.explicit)
    profile.party.group_composition = Slot(value="2 adults", status=Provenance.explicit)
    profile.budget.total_budget = Slot(value="Rs 50000", status=Provenance.explicit)

    selected = select_for_round(profile, [], round_number=1, already_asked=set())
    paths = {s.slot_path for s in selected}
    # Explicit slots are never re-asked (problem statement §6.2).
    assert "fundamentals.travel_dates" not in paths
    assert "fundamentals.trip_duration" not in paths
    assert "party.mobility" not in paths
    assert "party.group_composition" not in paths
    assert "budget.total_budget" not in paths


@pytest.mark.phase4
@pytest.mark.ec("EC-A-02")
def test_p4_tension_always_ranks_into_the_selection():
    profile = TravellerProfile()
    tension = Tension(id="t1", slots=["budget.budget_style", "accommodation.property_character"], description="contradiction")
    selected = select_for_round(profile, [tension], round_number=1, already_asked=set())
    assert any(s.slot_path == "tension:t1" for s in selected)
    # Exactly one question per tension -- not split into multiple.
    assert sum(1 for s in selected if s.slot_path == "tension:t1") == 1


def test_p4_round2_capped_at_3_and_skipped_below_threshold():
    profile = TravellerProfile()
    profile.taste.wellness = Slot(value="not important", status=Provenance.explicit)
    already = {"fundamentals.travel_dates", "fundamentals.trip_duration", "party.group_composition", "party.mobility"}
    selected = select_for_round(profile, [], round_number=2, already_asked=already)
    assert len(selected) <= ROUND2_MAX_QUESTIONS

    # Only trivial-weight slots left unknown -> below the info-value
    # threshold -> round 2 is skipped entirely.
    all_paths = {
        f"{group}.{field}"
        for group in ("fundamentals", "party", "budget", "taste", "accommodation", "transport")
        for field in type(getattr(profile, group)).model_fields
    }
    skip_selected = select_for_round(profile, [], round_number=2, already_asked=all_paths - {"taste.wellness"})
    assert skip_selected == []


def test_p4_is_you_decide():
    assert is_you_decide("You decide")
    assert is_you_decide("you decide")
    assert is_you_decide("whatever you think")
    assert not is_you_decide("10 days please")
    assert not is_you_decide("we'll figure it out ourselves without any help from you at all")


@pytest.mark.phase4
@pytest.mark.ec("EC-B-04")
def test_p4_you_decide_applies_defaults_and_produces_disclosure_notes():
    profile = TravellerProfile()
    selected = select_for_round(profile, [], round_number=1, already_asked=set())
    updated, applied, resolved_tensions = apply_you_decide(profile, selected)

    assert len(applied) == len(selected)
    for note in applied:
        assert note.reason  # non-empty disclosure
    # Slots that had a default applied are no longer "unknown".
    for slot_path in (s.slot_path for s in selected):
        group_name, field_name = slot_path.split(".", 1)
        slot = getattr(getattr(updated, group_name), field_name)
        assert slot.status != Provenance.unknown


@pytest.mark.phase4
@pytest.mark.ec("EC-B-04")
def test_p4_you_decide_resolves_selected_tensions():
    profile = TravellerProfile()
    tension = Tension(id="t1", slots=["budget.budget_style"], description="x")
    selected = select_for_round(profile, [tension], round_number=1, already_asked=set())
    _updated, _applied, resolved = apply_you_decide(profile, selected)
    assert any(t.id == "t1" for t in resolved)


def test_p4_persona_classification():
    honeymoon = TravellerProfile(party=PartyProfile(special_occasion=Slot(value="honeymoon", status=Provenance.explicit)))
    assert classify_persona(honeymoon) == "honeymoon_couple"

    backpacker = TravellerProfile(budget=BudgetProfile(budget_style=Slot(value=BudgetStyle.backpacker, status=Provenance.explicit)))
    assert classify_persona(backpacker) == "backpacker_solo"

    photographer = TravellerProfile(
        taste=TasteProfile(interest_weights=Slot(value={Interest.photography: 9}, status=Provenance.explicit))
    )
    assert classify_persona(photographer) == "photography_culture"

    assert classify_persona(TravellerProfile()) == "default"


@pytest.mark.ec("EC-A-15")
def test_p4_seasonal_heat_warning_fires_for_desert_leg_in_may():
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="15 May", status=Provenance.explicit)
    profile.taste.interest_weights = Slot(value={Interest.desert_dunes: 8}, status=Provenance.explicit)
    warnings = seasonal_warnings(profile, "")
    assert warnings
    assert "heat" in warnings[0].lower() or "45" in warnings[0]


def test_p4_no_seasonal_warning_outside_heat_months():
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="15 Dec", status=Provenance.explicit)
    profile.taste.interest_weights = Slot(value={Interest.desert_dunes: 8}, status=Provenance.explicit)
    assert seasonal_warnings(profile, "") == []


def test_p4_rank_candidates_never_selects_explicit_slots():
    profile = TravellerProfile()
    profile.fundamentals.origin = Slot(value="Delhi", status=Provenance.explicit)
    candidates = rank_candidates(profile, [], set())
    assert all(c.slot_path != "fundamentals.origin" for c in candidates)
