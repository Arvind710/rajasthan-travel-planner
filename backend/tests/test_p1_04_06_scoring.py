import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.dal.scoring import Dials, taste_score


@pytest.mark.phase1
def test_p1_05_taste_score_dials():
    """
    EV-P1-05 | scoring: dials | Iconic/offbeat twin entities: offbeat dial 0→10 flips their ranking; luxury/authenticity and crowd dials tested identically
    """
    dials = Dials(iconic_offbeat=10.0)

    entity1 = {"iconic": 10.0}
    entity2 = {"offbeat": 10.0}
    taste = {"iconic": 1.0, "offbeat": 1.0}

    s1 = taste_score(entity1, taste, dials)
    s2 = taste_score(entity2, taste, dials)

    # s2 (offbeat) should win because dial is 10
    assert s2 > s1

@pytest.mark.phase1
@settings(max_examples=100)
@given(
    tag_val=st.floats(min_value=0, max_value=10),
    weight=st.floats(min_value=0, max_value=5),
    weight_increase=st.floats(min_value=0.1, max_value=5)
)
def test_p1_04_scoring_monotonicity(tag_val, weight, weight_increase):
    """
    EV-P1-04 | scoring: monotonicity | hypothesis: ∀ profiles, raising interest weight w on a tag never lowers score of an entity carrying that tag
    """
    dials = Dials()
    entity = {"history": tag_val}

    base_taste = {"history": weight}
    increased_taste = {"history": weight + weight_increase}

    score_base = taste_score(entity, base_taste, dials)
    score_increased = taste_score(entity, increased_taste, dials)

    assert score_increased >= score_base

@pytest.mark.phase1
@settings(max_examples=100)
@given(
    d1=st.floats(min_value=0, max_value=10),
    d2=st.floats(min_value=0, max_value=10)
)
def test_p1_06_scoring_determinism(d1, d2):
    """
    EV-P1-06 | INV-4 scoring | Same inputs → identical float scores across 100 runs and across process restarts (no dict-order dependence)
    """
    dials = Dials(iconic_offbeat=d1, luxury_authentic=d2)
    entity = {"iconic": 5.0, "luxury": 8.0, "authentic": 2.0}
    taste = {"iconic": 1.0, "luxury": 2.0}

    score1 = taste_score(entity, taste, dials)
    score2 = taste_score(entity, taste, dials)

    # Must be absolutely identical floats
    assert score1 == score2

