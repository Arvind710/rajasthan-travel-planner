"""Phase 4 §4.3: Traveller Profile Agent -- merge precedence, taste-vector
normalization, hard-constraint extraction, freeze-once guard. Pure code."""

import pytest

from app.agents.profile import (
    ProfileAlreadyFrozenError,
    compute_dials,
    compute_hard_constraints,
    compute_taste_vector,
    freeze,
    merge_profiles,
    merge_slot,
)
from app.models.traveller import Interest, Provenance, Slot, TravellerProfile
from app.orchestrator.blackboard import Blackboard


@pytest.mark.phase4
def test_p4_merge_slot_precedence_explicit_beats_inferred():
    explicit = Slot(value="A", status=Provenance.explicit)
    inferred = Slot(value="B", status=Provenance.inferred, confidence=0.9)
    assert merge_slot(explicit, inferred) is explicit
    assert merge_slot(inferred, explicit) is explicit


@pytest.mark.phase4
@pytest.mark.ec("EC-B-02")
def test_p4_merge_slot_newer_explicit_wins_over_older_explicit():
    old = Slot(value="8 days", status=Provenance.explicit)
    new = Slot(value="12 days", status=Provenance.explicit)
    assert merge_slot(old, new) is new


def test_p4_merge_slot_unknown_never_regresses_known_value():
    known = Slot(value="A", status=Provenance.explicit)
    unknown = Slot()
    assert merge_slot(known, unknown) is known


def test_p4_merge_slot_inferred_prefers_higher_confidence():
    low = Slot(value="A", status=Provenance.inferred, confidence=0.3)
    high = Slot(value="B", status=Provenance.inferred, confidence=0.8)
    assert merge_slot(low, high) is high
    assert merge_slot(high, low) is high


def test_p4_merge_profiles_field_by_field():
    base = TravellerProfile()
    base.fundamentals.trip_duration = Slot(value=5, status=Provenance.explicit)
    incoming = TravellerProfile()
    incoming.party.mobility = Slot(value="wheelchair user", status=Provenance.explicit)

    merged = merge_profiles(base, incoming)
    assert merged.fundamentals.trip_duration.value == 5
    assert merged.party.mobility.value == "wheelchair user"
    # base/incoming untouched
    assert base.party.mobility.status == Provenance.unknown


def test_p4_taste_vector_normalizes_to_sum_one():
    profile = TravellerProfile()
    profile.taste.interest_weights = Slot(
        value={Interest.forts_palaces: 8, Interest.food: 2}, status=Provenance.explicit
    )
    vector = compute_taste_vector(profile)
    assert abs(sum(vector.values()) - 1.0) < 1e-9
    assert vector["forts_palaces"] == pytest.approx(0.8)
    assert vector["food"] == pytest.approx(0.2)


def test_p4_taste_vector_defaults_to_even_split_when_unset():
    vector = compute_taste_vector(TravellerProfile())
    assert abs(sum(vector.values()) - 1.0) < 1e-9
    assert len(vector) == len(Interest)


def test_p4_dials_default_to_neutral_five():
    dials = compute_dials(TravellerProfile())
    assert dials.iconic_offbeat == 5.0
    assert dials.luxury_authenticity == 5.0
    assert dials.crowd_tolerance == 5.0


@pytest.mark.phase4
@pytest.mark.ec("EC-A-13")
def test_p4_hard_constraints_detect_accessibility_from_free_text():
    profile = TravellerProfile()
    profile.party.mobility = Slot(value="grandma can't climb stairs", status=Provenance.explicit)
    hc = compute_hard_constraints(profile)
    assert hc["accessibility_required"] is True


def test_p4_hard_constraints_default_drive_cap_is_conservative():
    hc = compute_hard_constraints(TravellerProfile())
    assert hc["max_drive_hours_per_day"] == 6


def test_p4_freeze_is_idempotent_guarded():
    bb = Blackboard(trip_id="t1")
    freeze(bb)
    assert bb.profile_frozen is not None
    assert bb.taste_vector
    with pytest.raises(ProfileAlreadyFrozenError):
        freeze(bb)


def test_p4_freeze_copies_not_aliases():
    bb = Blackboard(trip_id="t2")
    bb.profile.fundamentals.trip_duration = Slot(value=5, status=Provenance.explicit)
    freeze(bb)
    bb.profile.fundamentals.trip_duration = Slot(value=99, status=Provenance.explicit)
    assert bb.profile_frozen.fundamentals.trip_duration.value == 5
