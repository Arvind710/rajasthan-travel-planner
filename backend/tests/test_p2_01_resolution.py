from datetime import datetime, timezone

import pytest

from ingestion.normalize.resolve import is_match, merge_records


@pytest.mark.phase2
@pytest.mark.ec("EC-E-03")
def test_tricky_resolution_cases():
    # Case 1: Taj Lake Palace vs Lake Palace Udaipur
    rec1 = {
        "name": "Taj Lake Palace",
        "city_id": "udaipur",
        "geo_lat": 24.575,
        "geo_lon": 73.680
    }
    rec2 = {
        "name": "Lake Palace Udaipur",
        "city_id": "udaipur",
        "geo_lat": 24.576,
        "geo_lon": 73.681
    }
    assert is_match(rec1, rec2)

    # Case 2: Mehrangarh vs Mehrangarh Fort Museum
    rec3 = {
        "name": "Mehrangarh",
        "city_id": "jodhpur",
        "geo_lat": 26.297,
        "geo_lon": 73.018
    }
    rec4 = {
        "name": "Mehrangarh Fort Museum",
        "city_id": "jodhpur",
        "geo_lat": 26.297,
        "geo_lon": 73.018
    }
    assert is_match(rec3, rec4)

    # Case 3: Zostel Jaipur vs Zostel Jodhpur (Must NOT merge)
    rec5 = {
        "name": "Zostel Jaipur",
        "city_id": "jaipur"
    }
    rec6 = {
        "name": "Zostel Jodhpur",
        "city_id": "jodhpur"
    }
    assert not is_match(rec5, rec6)

    # Case 4: "Pearl Palace Hotel" vs "Pearl Palace Heritage" (both real, both
    # Jaipur, near-identical names) -- different coords/addresses must beat
    # name similarity; these must NOT merge (edgecase.md EC-E-03).
    rec7 = {
        "name": "Pearl Palace Hotel",
        "city_id": "jaipur",
        "geo_lat": 26.9124,
        "geo_lon": 75.8080,
    }
    rec8 = {
        "name": "Pearl Palace Heritage",
        "city_id": "jaipur",
        "geo_lat": 26.9247,
        "geo_lon": 75.8271,
    }
    assert not is_match(rec7, rec8)


@pytest.mark.phase2
@pytest.mark.ec("EC-E-04")
def test_merge_provenance():
    base_time = datetime(2026, 7, 15, tzinfo=timezone.utc)
    new_time = datetime(2026, 7, 16, tzinfo=timezone.utc)

    existing = {
        "name": "Lake Palace",
        "source_tier": 2,
        "fetched_at": base_time,
        "source_url": "http://source.a",
        "provenance": {"http://source.a": base_time.isoformat()}
    }

    new_rec = {
        "name": "Taj Lake Palace",
        "source_tier": 1,
        "fetched_at": new_time,
        "source_url": "http://source.b"
    }

    merged = merge_records(existing, new_rec)

    # Tier 1 wins over Tier 2
    assert merged["name"] == "Taj Lake Palace"
    assert merged["source_tier"] == 1
    # Provenance retains both
    assert "http://source.a" in merged["provenance"]
    assert "http://source.b" in merged["provenance"]


@pytest.mark.phase2
@pytest.mark.ec("EC-E-15")
def test_same_tier_conflict_recency_wins_and_confidence_lowered():
    base_time = datetime(2026, 7, 15, tzinfo=timezone.utc)
    newer_time = datetime(2026, 7, 16, tzinfo=timezone.utc)

    existing = {
        "name": "Amber Fort",
        "source_tier": 2,
        "fetched_at": base_time,
        "source_url": "http://source.a",
        "open_hours": "08:00-17:00",
        "confidence": 0.9,
    }
    new_rec = {
        "name": "Amber Fort",
        "source_tier": 2,
        "fetched_at": newer_time,
        "source_url": "http://source.b",
        "open_hours": "09:00-18:00",
    }

    merged = merge_records(existing, new_rec)

    # Two equally-trusted (same-tier) sources disagree on hours -- recency wins.
    assert merged["open_hours"] == "09:00-18:00"
    assert merged["source_url"] == "http://source.b"
    # ...and the disagreement itself lowers confidence, it's never left untouched.
    assert merged["confidence"] < 0.9
