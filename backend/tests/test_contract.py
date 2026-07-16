import pytest
from pydantic import ValidationError

from app.models.plan import NodeMeta, PlanDocument
from app.models.traveller import Provenance, Slot, TravellerProfile


@pytest.mark.phase0
def test_p0_02_serialization():
    # Fully populated TravellerProfile
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="2023-11-01", status=Provenance.explicit)
    profile.taste.iconic_offbeat_dial = Slot(value=5, status=Provenance.inferred, confidence=0.9)

    data = profile.model_dump()
    profile2 = TravellerProfile.model_validate(data)
    assert profile.model_dump() == profile2.model_dump()

    # Empty profile
    empty_profile = TravellerProfile()
    empty_data = empty_profile.model_dump()
    empty_profile2 = TravellerProfile.model_validate(empty_data)
    assert empty_profile.model_dump() == empty_profile2.model_dump()

    # PlanDocument roundtrip
    plan = PlanDocument()
    plan_data = plan.model_dump()
    plan2 = PlanDocument.model_validate(plan_data)
    assert plan.model_dump() == plan2.model_dump()

@pytest.mark.phase0
def test_p0_03_slot_semantics():
    # inferred requires confidence
    with pytest.raises(ValidationError, match="confidence must be provided when status is inferred"):
        Slot(value="test", status=Provenance.inferred)

    # explicit requires value
    with pytest.raises(ValidationError, match="value must be provided when status is explicit"):
        Slot(status=Provenance.explicit)

    # unknown must not have value
    with pytest.raises(ValidationError, match="value must not be provided when status is unknown"):
        Slot(value="something", status=Provenance.unknown)

    # valid cases
    slot1 = Slot(value="test", status=Provenance.inferred, confidence=0.8)
    assert slot1.confidence == 0.8
    slot2 = Slot(value="test", status=Provenance.explicit)
    assert slot2.value == "test"
    slot3 = Slot(status=Provenance.unknown)
    assert slot3.value is None

def get_subclasses(cls):
    subclasses = set(cls.__subclasses__())
    for subclass in cls.__subclasses__():
        subclasses.update(get_subclasses(subclass))
    return subclasses

@pytest.mark.phase0
def test_p0_07_node_meta_groundwork():
    # Introspect all recommendation-bearing models in PlanDocument
    # to ensure they embed NodeMeta (kb_ids, links, verification)

    node_meta_subclasses = get_subclasses(NodeMeta)

    # Just verify that NodeMeta has the required fields
    fields = NodeMeta.model_fields
    assert 'kb_ids' in fields
    assert 'links' in fields
    assert 'verification' in fields

    # Verify key recommendation models actually subclass NodeMeta
    from app.models.plan import (
        Activity,
        BudgetLedger,
        Day,
        LogisticsDossier,
        PracticalCompanion,
        StayRecommendation,
        TransportLeg,
        TripAtAGlance,
    )

    assert Activity in node_meta_subclasses
    assert StayRecommendation in node_meta_subclasses
    assert TransportLeg in node_meta_subclasses
    assert Day in node_meta_subclasses
    assert TripAtAGlance in node_meta_subclasses
    assert LogisticsDossier in node_meta_subclasses
    assert BudgetLedger in node_meta_subclasses
    assert PracticalCompanion in node_meta_subclasses
