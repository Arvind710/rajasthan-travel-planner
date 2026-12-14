"""P2b (2026-12 revival): make the most of the existing KB.

- Google ratings, present on ~96% of stays/restaurants but previously never
  read, now drive the rankers' quality term (shrunk by review count).
- A city with fewer than MIN_STAYS_FOR_OVERNIGHT selectable stays is never an
  overnight stop, and says why in the rejected list.
"""

from app.agents import routing
from app.agents.routing import CityCandidate, annotate_rejected_cities, enumerate_circuits
from app.dal.scoring import rating_fields, rating_quality
from app.dal.routing import RoadLeg


def test_rating_fields_reads_numeric_pairs_only():
    assert rating_fields({"google_rating": 4.6, "google_reviews": 669}) == {"google_rating": 4.6, "google_reviews": 669}
    assert rating_fields({"google_rating": "4.2", "google_reviews": "27154"}) == {"google_rating": 4.2, "google_reviews": 27154}
    assert rating_fields({"google_rating": 4.6}) == {}
    assert rating_fields({"google_rating": None, "google_reviews": 10}) == {}
    assert rating_fields({"google_rating": 4.5, "google_reviews": 0}) == {}
    assert rating_fields(None) == {}


def test_rating_quality_shrinks_small_samples():
    few = rating_quality({"google_rating": 4.9, "google_reviews": 8}, 0.5)
    many = rating_quality({"google_rating": 4.5, "google_reviews": 6000}, 0.5)
    assert many > few  # 4.5 from 6,000 reviews beats 4.9 from 8
    assert 0.0 <= few <= 1.0 and 0.0 <= many <= 1.0


def test_rating_quality_falls_back_to_confidence():
    assert rating_quality({}, 0.8) == 0.8
    assert rating_quality({"price_band": "mid_range"}, None) == 0.5


def _city(cid: str, stays: int | None) -> CityCandidate:
    return CityCandidate(id=cid, name=cid.title(), ideal_nights=2, taste_fit=0.9, schedulable_units=20, stays_count=stays)


def test_city_without_stays_is_never_an_overnight_stop():
    cities = [_city("bigcity", 50), _city("nohotel", 0)]
    roads = {
        ("bigcity", "nohotel"): RoadLeg(origin="bigcity", destination="nohotel", hours=1.0, quality=None, scenic_rating=None),
        ("nohotel", "bigcity"): RoadLeg(origin="nohotel", destination="bigcity", hours=1.0, quality=None, scenic_rating=None),
    }
    audits = enumerate_circuits(
        cities, roads, total_nights=4, max_drive_hours_per_day=6, pace=None, open_jaw_allowed=False
    )
    assert audits, "the well-covered city alone must still yield a circuit"
    assert all("Nohotel" not in a.city_sequence for a in audits)

    rejected = annotate_rejected_cities(audits[0], cities, 6)
    reasons = {r.city: r.reason for r in rejected}
    assert "places to stay" in reasons["Nohotel"]


def test_uncounted_stays_never_prune():
    # Hand-built candidates (stays_count=None) keep the old behaviour.
    assert routing._can_host_overnight(_city("x", None))
    assert not routing._can_host_overnight(_city("x", routing.MIN_STAYS_FOR_OVERNIGHT - 1))
    assert routing._can_host_overnight(_city("x", routing.MIN_STAYS_FOR_OVERNIGHT))
