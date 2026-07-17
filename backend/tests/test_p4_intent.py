"""Phase 4 §4.1: Intent Extraction Agent's deterministic pre-pass (no LLM) --
date/duration/currency hints and tension detection."""

import pytest

from app.agents.intent import (
    detect_language,
    detect_tensions,
    extract_currency_hints,
    extract_duration_hint,
    run_prepass,
)
from app.models.traveller import (
    AccommodationPrefs,
    BudgetProfile,
    BudgetStyle,
    DietaryProfile,
    PartyProfile,
    Provenance,
    Slot,
    StayCharacter,
    TravellerProfile,
)


@pytest.mark.phase4
def test_p4_extract_duration_hint():
    assert extract_duration_hint("8 days in late November") == 8
    assert extract_duration_hint("a 5-day trip") == 5
    assert extract_duration_hint("no duration mentioned here") is None


def test_p4_extract_currency_hints():
    hints = extract_currency_hints("budget around ₹60,000 per person, maybe $200 for shopping")
    currencies = {h.currency for h in hints}
    assert "INR" in currencies
    assert "USD" in currencies


@pytest.mark.phase4
@pytest.mark.ec("EC-A-11")
def test_p4_extract_currency_hints_bare_amount_has_unknown_currency():
    """"60k" (per person? total? INR? USD?) -- the deterministic pre-pass
    must NOT guess a currency for a bare amount; that ambiguity is exactly
    what forces the LLM step to mark it inferred+low-confidence rather than
    explicit (structurally guaranteed separately by Slot's own validator --
    see test_p4_intent_slot_schema_forbids_uncertain_explicit_values)."""
    hints = extract_currency_hints("around 60k total")
    assert hints
    assert hints[0].currency is None


@pytest.mark.phase4
@pytest.mark.ec("EC-A-11")
def test_p4_intent_slot_schema_forbids_uncertain_explicit_values():
    """The mechanized half of EC-A-11's "infer with confidence <0.8 ->
    becomes a confirmation, not an assumption": Slot's own validator makes it
    structurally impossible to ship an `inferred` value without a confidence
    number attached -- an LLM response that tried to mark "60k" as bald
    `explicit` fact without justification is exactly what this project's
    schema-as-contract design (architecture.md §1) is meant to prevent, but
    the model can still legitimately claim explicit for something the user
    stated outright, so the real guarantee is: it can never claim `inferred`
    -- the honest status for an ambiguous "60k" -- without disclosing how
    confident it is.
    """
    from pydantic import ValidationError

    from app.models.traveller import Slot

    with pytest.raises(ValidationError):
        Slot(value="60k", status=Provenance.inferred, confidence=None)


@pytest.mark.phase4
@pytest.mark.ec("EC-A-10")
def test_p4_currency_hints_handle_budget_extremes():
    """₹500 total / $1M / NOK / "money no object" -- the deterministic
    pre-pass must extract each without crashing or fabricating a value; the
    downstream infeasibility (EC-D-01) and no-forced-spend (EC-D-02) product
    behaviors are Phase 5 Budget Agent scope, not extraction."""
    cheap = extract_currency_hints("only Rs 500 total for the whole 5 days")
    assert cheap and cheap[0].currency == "INR" and cheap[0].amount_text == "500"

    luxury = extract_currency_hints("money is no object, up to $1M if needed")
    assert luxury and luxury[0].currency == "USD" and luxury[0].amount_text == "1M"

    foreign = extract_currency_hints("our budget is 5000 NOK")
    assert foreign and foreign[0].currency == "NOK" and foreign[0].amount_text == "5000"

    # "money no object" itself carries no parseable amount -- must not crash
    # or invent a number; an empty hint list is the honest result, left for
    # the LLM to mark budget.total_budget as e.g. "no object" (inferred).
    assert extract_currency_hints("honestly money is no object for this trip") == []


@pytest.mark.ec("EC-A-16")
def test_p4_detect_language_never_crashes_on_gibberish_or_empty():
    assert detect_language("") == "en"
    assert detect_language("   ") == "en"
    assert detect_language("asdkfj alksjdf laksjdf") in ("en", "so", "cy", "no")  # never raises


def test_p4_run_prepass_produces_all_hint_fields():
    hints = run_prepass("We're two couples, 8 days in late November, budget 60k per person.")
    assert hints.duration_days_hint == 8
    assert hints.detected_language
    assert hints.date_phrases
    assert hints.currency_hints


@pytest.mark.phase4
@pytest.mark.ec("EC-A-02")
def test_p4_detect_tensions_backpacker_budget_vs_palace_stays():
    profile = TravellerProfile(
        budget=BudgetProfile(budget_style=Slot(value=BudgetStyle.backpacker, status=Provenance.explicit)),
        accommodation=AccommodationPrefs(
            property_character=Slot(value=[StayCharacter.palace], status=Provenance.explicit)
        ),
    )
    tensions = detect_tensions(profile)
    assert any(t.id == "tension-budget-vs-stay-character" for t in tensions)


@pytest.mark.phase4
@pytest.mark.ec("EC-A-03")
def test_p4_detect_tensions_dates_vs_duration_mismatch():
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="10-15 Dec", status=Provenance.explicit)  # implies ~6 days
    profile.fundamentals.trip_duration = Slot(value=12, status=Provenance.explicit)
    tensions = detect_tensions(profile)
    assert any(t.id == "tension-dates-vs-duration" for t in tensions)


def test_p4_detect_tensions_consistent_dates_and_duration_no_tension():
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="10-15 Dec", status=Provenance.explicit)  # 6 days
    profile.fundamentals.trip_duration = Slot(value=6, status=Provenance.explicit)
    tensions = detect_tensions(profile)
    assert not any(t.id == "tension-dates-vs-duration" for t in tensions)


@pytest.mark.phase4
@pytest.mark.ec("EC-A-14")
def test_p4_detect_tensions_jain_diet_vs_street_food_adventurousness():
    profile = TravellerProfile(
        party=PartyProfile(
            dietary=Slot(value=[DietaryProfile.jain], status=Provenance.explicit),
            street_food_adventurousness=Slot(value=5, status=Provenance.explicit),
        )
    )
    tensions = detect_tensions(profile)
    assert any(t.id == "tension-jain-vs-street-food" for t in tensions)


def test_p4_no_tensions_for_a_clean_profile():
    profile = TravellerProfile()
    profile.budget.budget_style = Slot(value=BudgetStyle.mid_range, status=Provenance.explicit)
    assert detect_tensions(profile) == []
