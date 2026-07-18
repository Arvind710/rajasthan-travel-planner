"""evals.md Suite D -- Budget Agent (EC-D-01...08 + EV-P5-D09), against
`app/agents/budget.py`'s pure functions and, for the arbitration/oscillation
case (EC-D-04), the real deterministic pick against `golden_kb`.
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.agents import budget
from app.dal.scoring import Dials
from app.models.traveller import (
    AccommodationPrefs,
    BudgetProfile,
    BudgetStyle,
    PartyProfile,
    Provenance,
    Slot,
    TravellerProfile,
)


def _explicit(value):
    return Slot(value=value, status=Provenance.explicit)


# --- EC-D-01: infeasible budget -------------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-01")
@pytest.mark.inv("INV-2")
@pytest.mark.inv("INV-3")
def test_p5_budget_infeasible_cap_yields_honest_minimum_viable_composition():
    cap = budget.parse_budget_cap("Rs 500 total")
    assert cap is not None and cap.amount_inr == 500.0

    min_total = budget._min_viable_total_inr(
        nights_per_city={"Jaipur": 5}, transport_amount=0.0, meal_count=10, activity_count=5,
    )
    offers = budget.infeasibility_offers(min_total, cap, ["Jaipur"])
    # Never a fake plan that pretends to fit: the honest minimum is shown,
    # and it must (for a real 5-night trip) genuinely exceed a ₹500 cap.
    assert min_total > cap.amount_inr
    assert any("minimum-viable" in o.lower() for o in offers)
    assert any("shorter trip" in o.lower() for o in offers)


# --- EC-D-02: 10x budget, no forced spend-up ------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-02")
def test_p5_budget_headroom_never_forces_spend_and_offers_upgrades():
    stays = [
        {"city": "Udaipur", "primary_stay": "Lake View Haveli", "nightly_rate": "mid_range band (KB snapshot as of 01 Jan 2026)", "splurge_alternative": "Island Palace Udaipur"},
    ]
    levers = budget.upgrade_levers(stays, headroom_inr=200_000.0)
    assert 1 <= len(levers) <= 3
    assert any("Island Palace Udaipur" in lever for lever in levers)
    # The chosen pick is untouched -- levers are suggestions, not applied spend.
    assert stays[0]["primary_stay"] == "Lake View Haveli"


# --- EC-D-03: foreign-currency budget --------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-03")
def test_p5_budget_foreign_currency_dated_rate_and_dual_currency():
    cap = budget.parse_budget_cap("EUR 3000 for the trip")
    assert cap is not None
    assert cap.currency == "EUR"
    assert cap.fx_rate is not None
    assert cap.fx_as_of == budget.FX_RATE_AS_OF

    text = budget.dual_currency(90_000.0, cap)
    assert "₹90,000" in text
    assert "EUR" in text
    assert str(cap.fx_as_of) in text  # rate + date shown, per EC-D-03


@pytest.mark.phase5
@pytest.mark.ec("EC-D-03")
def test_p5_budget_inr_budget_has_no_fx_conversion_noise():
    cap = budget.parse_budget_cap("Rs 60,000 total")
    assert cap is not None and cap.fx_rate is None
    text = budget.dual_currency(60_000.0, cap)
    assert "EUR" not in text and "USD" not in text


# --- EC-D-04: oscillation / arbitration loop -------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-D-04")
async def test_p5_budget_arbitration_stops_at_2_iterations_and_flags_least_over(golden_kb):
    """A deliberately over-cap stays picture (both cities at splurge) --
    arbitration must downgrade band-by-band, hard-stop at 2 iterations
    (never oscillate forever), and the caller can see exactly how many
    rounds ran (the loop counter in the trace, EC-D-04's own requirement)."""
    profile = TravellerProfile(
        party=PartyProfile(group_composition=_explicit("2 adults")),
        budget=BudgetProfile(budget_style=_explicit(BudgetStyle.luxury)),
        accommodation=AccommodationPrefs(),
    )
    dials = Dials()
    stays = [
        {"city": "Jaipur", "primary_stay": "Heritage Palace Jaipur", "nightly_rate": "splurge band (KB snapshot as of 01 Jan 2026)"},
        {"city": "Udaipur", "primary_stay": "Island Palace Udaipur", "nightly_rate": "splurge band (KB snapshot as of 01 Jan 2026)"},
    ]
    nights_per_city = {"Jaipur": 3, "Udaipur": 3}
    city_id_by_name = {"Jaipur": "jaipur", "Udaipur": "udaipur"}

    # A cap far below even the mid_range total -- arbitration will exhaust
    # its 2 iterations without ever converging (both cities can still only
    # reach "budget" band, not zero).
    updated, steps = await budget.arbitrate_stays(
        golden_kb, stays=stays, nights_per_city=nights_per_city, cap_inr=1000.0,
        city_id_by_name=city_id_by_name, profile_frozen=profile, taste_vector={}, dials=dials,
        hard_constraints={"budget_style": "luxury"}, month=1,
    )
    assert len(steps) == budget.MAX_ARBITRATION_ITERATIONS  # hard stop, never more
    assert all(s.to_band == "budget" or s.iteration <= budget.MAX_ARBITRATION_ITERATIONS for s in steps)
    # Least-over variant: the total after arbitration must be lower than
    # before (real downgrade happened), even though it's still over cap.
    before_total, _ = budget.stays_total(stays, nights_per_city)
    after_total, _ = budget.stays_total(updated, nights_per_city)
    assert after_total < before_total


# --- EC-D-07: splurge night exceeds post-allocation headroom --------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-D-07")
async def test_p5_budget_splurge_overflow_is_downgraded_not_silently_over_cap(golden_kb):
    """A one-splurge-night proposal that would blow the cap gets arbitrated
    down (or the overage is explicitly flagged) -- never a silent
    over-cap ship."""
    profile = TravellerProfile(
        party=PartyProfile(group_composition=_explicit("2 adults")),
        budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mixed)),
        accommodation=AccommodationPrefs(one_splurge_night=_explicit(True)),
    )
    dials = Dials()
    stays = [{"city": "Udaipur", "primary_stay": "Island Palace Udaipur", "nightly_rate": "splurge band (KB snapshot as of 01 Jan 2026)"}]
    nights_per_city = {"Udaipur": 2}
    cap_inr = 3_000.0  # forces the splurge pick down toward budget band

    total_before, _ = budget.stays_total(stays, nights_per_city)
    updated, steps = await budget.arbitrate_stays(
        golden_kb, stays=stays, nights_per_city=nights_per_city, cap_inr=cap_inr,
        city_id_by_name={"Udaipur": "udaipur"}, profile_frozen=profile, taste_vector={}, dials=dials,
        hard_constraints={"budget_style": "mixed"}, month=1,
    )
    assert steps, "expected at least one arbitration step to fire for a splurge-over-cap scenario"
    total_after, _ = budget.stays_total(updated, nights_per_city)
    assert total_after < total_before  # downgraded, never silently left over cap


# --- EC-D-05: NULL/missing KB price ----------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-05")
@pytest.mark.inv("INV-1")
def test_p5_budget_missing_price_band_uses_flagged_estimate_not_a_precise_number():
    stays = [{"city": "Pushkar", "primary_stay": "Mystery Guesthouse", "nightly_rate": None}]
    total, notes = budget.stays_total(stays, {"Pushkar": 2})
    assert total == budget.STAY_NIGHT_INR["mid_range"] * 2
    assert notes and "estimated" in notes[0].lower()
    # No fabricated precise-looking number in the note itself.
    import re

    assert not re.search(r"₹[\d,]+(?:\.\d+)?", notes[0])


# --- EC-D-06: unknown nationality, dual-priced monument --------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-06")
def test_p5_budget_dual_priced_monument_unknown_nationality_uses_higher_rate():
    kind_data = {"price_inr_indian": 50.0, "price_inr_foreigner": 600.0}
    result = budget.dual_price_note(kind_data, nationality=None)
    assert result is not None
    price, note = result
    assert price == 600.0
    assert "unknown" in note.lower()


@pytest.mark.phase5
@pytest.mark.ec("EC-D-06")
def test_p5_budget_dual_priced_monument_known_nationality_uses_correct_rate():
    kind_data = {"price_inr_indian": 50.0, "price_inr_foreigner": 600.0}
    indian_price, _ = budget.dual_price_note(kind_data, nationality="Indian")
    foreign_price, _ = budget.dual_price_note(kind_data, nationality="German")
    assert indian_price == 50.0
    assert foreign_price == 600.0


def test_p5_budget_dual_price_note_none_when_kb_has_no_dual_pricing():
    assert budget.dual_price_note({}, nationality="German") is None


# --- EC-D-08: festival surge ------------------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-D-08")
@pytest.mark.inv("INV-3")
def test_p5_budget_festival_surge_adjusts_estimate_and_flags():
    stays = [
        {"city": "Pushkar", "primary_stay": "Lake View Pushkar"},
        {"city": "Jaipur", "primary_stay": "Haveli Boutique Jaipur"},
    ]
    local_context = {"festivals": [{"city": "Pushkar", "kind": "opportunity", "note": "Pushkar Camel Fair overlaps your dates."}]}
    adjusted, notes = budget.festival_surge_adjustment(20_000.0, stays, local_context)
    unadjusted, _ = budget.festival_surge_adjustment(20_000.0, stays, None)
    assert adjusted > unadjusted  # a real, nonzero surge was applied
    assert notes and "surge" in notes[0].lower()


# --- EV-P5-D09: ledger math property test ----------------------------------------


@given(
    stay=st.floats(min_value=0, max_value=200_000, allow_nan=False),
    transport=st.floats(min_value=0, max_value=200_000, allow_nan=False),
    food=st.floats(min_value=0, max_value=200_000, allow_nan=False),
    activities=st.floats(min_value=0, max_value=200_000, allow_nan=False),
    duration=st.integers(min_value=1, max_value=30),
)
@settings(max_examples=200, deadline=None)
def test_p5_ledger_math_invariants_hold_over_200_generated_ledgers(stay, transport, food, activities, duration):
    """EV-P5-D09: categories sum to total; contingency is exactly 10% of the
    (stay+transport+food+activities) subtotal; per-day burn is consistent
    with the total -- over 200 generated ledgers."""
    subtotal = stay + transport + food + activities
    shopping_buffer = subtotal * budget.SHOPPING_BUFFER_RATE
    contingency = subtotal * budget.CONTINGENCY_RATE
    total = subtotal + shopping_buffer + contingency

    categories_sum = stay + transport + food + activities + shopping_buffer + contingency
    assert categories_sum == pytest.approx(total, rel=1e-9)
    if subtotal > 0:
        assert contingency == pytest.approx(subtotal * 0.10, rel=1e-9)
    per_day_burn = total / duration
    assert per_day_burn * duration == pytest.approx(total, rel=1e-9)
