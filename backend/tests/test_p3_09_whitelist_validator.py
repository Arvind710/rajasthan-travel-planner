"""EV-P3-06 / EC-F-03 / INV-1: an LLM returning valid JSON that selects a
candidate id NOT in the whitelist it was given must be treated as a schema
violation -- the deterministic top-ranked candidate is substituted and an
incident is logged. This is INV-1's enforcement point.

Phase 3's stub agents don't select entities yet (real per-domain candidate
selection is Phase 4-5), so this validates the reusable primitive real agents
will call, using a fixture-shaped scenario (an LLM answer naming
"ghost-99", a KB whitelist that doesn't contain it).
"""

import logging

import pytest

from app.orchestrator.whitelist import validate_candidate_id


@pytest.mark.phase3
@pytest.mark.ec("EC-F-03")
@pytest.mark.inv("INV-1")
def test_p3_09_in_whitelist_id_passes_through_unchanged():
    result = validate_candidate_id(
        "stay-taj-lake-palace",
        whitelist=["stay-taj-lake-palace", "stay-old-haveli"],
        deterministic_fallback="stay-old-haveli",
        agent="stays",
        trip_id="trip-1",
    )
    assert result == "stay-taj-lake-palace"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-03")
@pytest.mark.inv("INV-1")
def test_p3_09_hallucinated_ghost_id_rejected_and_top_pick_substituted(caplog):
    whitelist = ["stay-taj-lake-palace", "stay-old-haveli"]

    with caplog.at_level(logging.WARNING, logger="app.orchestrator.whitelist"):
        result = validate_candidate_id(
            "ghost-99",  # not in the KB-backed whitelist the model was given
            whitelist=whitelist,
            deterministic_fallback="stay-taj-lake-palace",  # the non-LLM top pick
            agent="stays",
            trip_id="trip-1",
        )

    # Deterministic top-ranked candidate wins, never the hallucinated id.
    assert result == "stay-taj-lake-palace"
    assert result != "ghost-99"

    # Incident logged (this IS the audit trail EC-A-07's traces read).
    incidents = [r for r in caplog.records if "whitelist_violation" in r.message]
    assert len(incidents) == 1
    assert "ghost-99" in incidents[0].message
    assert "stays" in incidents[0].message


@pytest.mark.phase3
@pytest.mark.ec("EC-F-03")
def test_p3_09_empty_whitelist_always_rejects():
    result = validate_candidate_id(
        "anything",
        whitelist=[],
        deterministic_fallback="fallback-id",
        agent="itinerary",
    )
    assert result == "fallback-id"
