"""Item #2: origin gateway cities + the arrival leg.

Proves the three guarantees: a gateway is never a destination, a home origin
resolves to its gateway (and a destination name never does), and the arrival
leg is built from real KB logistics -- or omitted entirely, never fabricated,
when that data is absent.
"""

from datetime import date, datetime, timezone

import pytest

from app.agents import transport
from app.dal import discover
from app.db.models import City, RoadMatrix
from app.models.traveller import TravellerProfile

_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _city(cid: str, name: str, slug: str, *, is_gateway: bool = False) -> City:
    return City(id=cid, name=name, slug=slug, source_url="https://example.test", fetched_at=_NOW, is_gateway=is_gateway)


async def _seed(session, rows: list) -> None:
    session.add_all(rows)
    await session.commit()


@pytest.mark.asyncio
async def test_gateway_excluded_from_destination_pool(db_session):
    await _seed(db_session, [
        _city("city-jaipur", "Jaipur", "jaipur"),
        _city("gw-delhi", "Delhi", "delhi", is_gateway=True),
    ])
    ids = {c.id for c in await discover.list_cities(db_session)}
    assert "city-jaipur" in ids
    assert "gw-delhi" not in ids  # a gateway is never somewhere the plan sends you


@pytest.mark.asyncio
async def test_resolve_gateway_only_matches_gateways(db_session):
    await _seed(db_session, [
        _city("city-jaipur", "Jaipur", "jaipur"),
        _city("gw-delhi", "Delhi", "delhi", is_gateway=True),
    ])
    gw = await discover.resolve_gateway(db_session, "Delhi")
    assert gw is not None and gw.id == "gw-delhi"
    assert await discover.resolve_gateway(db_session, "Jaipur") is None  # a destination is not a gateway
    assert await discover.resolve_gateway(db_session, "Narnia") is None  # unknown origin


@pytest.mark.asyncio
async def test_arrival_leg_built_from_kb_road_data(db_session):
    await _seed(db_session, [
        _city("city-jaipur", "Jaipur", "jaipur"),
        _city("gw-delhi", "Delhi", "delhi", is_gateway=True),
        RoadMatrix(origin_city_id="gw-delhi", destination_city_id="city-jaipur", road_hours=5.5, road_quality="good"),
    ])
    leg = await transport.plan_arrival_leg(
        db_session,
        origin_str="Delhi",
        first_city_id="city-jaipur",
        first_city_name="Jaipur",
        start_date=date(2026, 11, 1),
        profile_frozen=TravellerProfile(),
        hard_constraints={},
    )
    assert leg is not None
    assert (leg.origin_id, leg.destination_id) == ("gw-delhi", "city-jaipur")
    assert leg.road_hours == 5.5


@pytest.mark.asyncio
async def test_no_arrival_leg_without_grounded_data(db_session):
    # Gateway resolves, but there's no road-matrix row and no named service ->
    # we must NOT fabricate a leg (the whole reason this gap existed).
    await _seed(db_session, [
        _city("city-jaipur", "Jaipur", "jaipur"),
        _city("gw-delhi", "Delhi", "delhi", is_gateway=True),
    ])
    leg = await transport.plan_arrival_leg(
        db_session,
        origin_str="Delhi",
        first_city_id="city-jaipur",
        first_city_name="Jaipur",
        start_date=date(2026, 11, 1),
        profile_frozen=TravellerProfile(),
        hard_constraints={},
    )
    assert leg is None


@pytest.mark.asyncio
async def test_no_arrival_leg_when_origin_is_a_destination(db_session):
    # Origin resolves to a real city that isn't a gateway -> no arrival leg,
    # even though road data between the two exists.
    await _seed(db_session, [
        _city("city-jaipur", "Jaipur", "jaipur"),
        _city("city-udaipur", "Udaipur", "udaipur"),
        RoadMatrix(origin_city_id="city-udaipur", destination_city_id="city-jaipur", road_hours=6.0),
    ])
    leg = await transport.plan_arrival_leg(
        db_session,
        origin_str="Udaipur",
        first_city_id="city-jaipur",
        first_city_name="Jaipur",
        start_date=date(2026, 11, 1),
        profile_frozen=TravellerProfile(),
        hard_constraints={},
    )
    assert leg is None


@pytest.mark.asyncio
async def test_no_arrival_leg_when_origin_blank(db_session):
    await _seed(db_session, [_city("city-jaipur", "Jaipur", "jaipur")])
    leg = await transport.plan_arrival_leg(
        db_session,
        origin_str="",
        first_city_id="city-jaipur",
        first_city_name="Jaipur",
        start_date=date(2026, 11, 1),
        profile_frozen=TravellerProfile(),
        hard_constraints={},
    )
    assert leg is None
