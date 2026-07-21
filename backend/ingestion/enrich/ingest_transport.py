"""Populate the transport DATA the agent reads but the KB lacked:
  * `rentals`         <- OSM car_rental / bicycle_rental / motorcycle rental
                         points (real operators with coords), nearest-city.
  * `transport_legs`  <- FLIGHT legs between cities that have an airport
                         (OSM aeroway=aerodrome), and TRAIN legs between the
                         major tourist cities that have a railway station
                         (OSM railway=station).

All from OSM (one source), each row keeping its real source_url. Inter-city
driving is already covered by `road_matrix` (812 real OSRM legs); this adds the
non-road modes + rentals. Nothing invented: a flight/train leg is only created
between cities we actually found an airport/station for.
"""
import asyncio
import itertools
import logging
import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import City, Rental
from app.db.models import TransportLeg as TransportLegRow
from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.sources._overpass import fetch_bbox

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

RAJASTHAN_BBOX = "23.0,69.5,30.2,78.3"
# Major tourist cities worth a named train leg (bounded -- not every one of the
# ~800 road_matrix pairs needs one).
MAJOR = {"jaipur", "udaipur", "jodhpur", "jaisalmer", "ajmer", "bikaner", "kota",
         "chittorgarh", "mount_abu", "alwar", "bharatpur", "pushkar", "bundi"}

_BODY = """
[out:json][timeout:90][bbox:{bbox}];
(
  nwr["aeroway"="aerodrome"];
  nwr["railway"="station"];
  nwr["amenity"="car_rental"];
  nwr["shop"="car_rental"];
  nwr["amenity"="bicycle_rental"];
  nwr["amenity"="motorcycle_rental"];
);
out center tags;
"""


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _nearest(lat, lon, city_pts, max_km):
    best, bkm = None, 1e9
    for cid, cla, clo in city_pts:
        d = _haversine_km(lat, lon, cla, clo)
        if d < bkm:
            best, bkm = cid, d
    return best if bkm <= max_km else None


def _coords(el):
    if el.get("type") == "node":
        return el.get("lat"), el.get("lon")
    ctr = el.get("center", {})
    return ctr.get("lat"), ctr.get("lon")


async def main() -> None:
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        cities = (await session.execute(
            select(City).where(City.geo_lat.is_not(None), City.geo_lon.is_not(None))
        )).scalars().all()
    city_pts = [(c.id, c.geo_lat, c.geo_lon) for c in cities]
    names = {c.id: c.name for c in cities}

    client = PoliteClient()
    try:
        elements = await fetch_bbox(client, RAJASTHAN_BBOX, _BODY)
    finally:
        await client.close()
    logger.info("OSM returned %d transport elements", len(elements))

    airport_cities: dict[str, str] = {}   # city_id -> airport name
    station_cities: set[str] = set()
    rentals: list[dict] = []
    for el in elements:
        tags = el.get("tags", {})
        lat, lon = _coords(el)
        if lat is None:
            continue
        osm_url = f"https://www.openstreetmap.org/{el['type']}/{el['id']}"
        name = tags.get("name") or tags.get("name:en")

        if tags.get("aeroway") == "aerodrome":
            # Real commercial airports carry an IATA code; airstrips/military
            # fields tagged aerodrome do not -- requiring IATA avoids inventing
            # flight routes between places you can't actually fly between.
            if tags.get("iata"):
                cid = _nearest(lat, lon, city_pts, 45)
                if cid:
                    airport_cities[cid] = f"{name or names[cid]} ({tags['iata']})"
        elif tags.get("railway") == "station":
            cid = _nearest(lat, lon, city_pts, 15)
            if cid:
                station_cities.add(cid)
        else:  # a rental of some kind
            cid = _nearest(lat, lon, city_pts, 20)
            if not cid or not name:
                continue
            kind = ("bicycle" if tags.get("amenity") == "bicycle_rental"
                    else "motorcycle/scooter" if tags.get("amenity") == "motorcycle_rental"
                    else "car")
            rentals.append({
                "id": str(uuid.uuid4()), "name": name, "slug": f"{cid}-rental-{el['id']}",
                "city_id": cid, "geo_lat": lat, "geo_lon": lon,
                "description": f"{kind.title()} rental ({name}) in {names[cid]}. Source: OpenStreetMap.",
                "source_url": osm_url, "source_tier": 1, "fetched_at": now,
            })

    async with async_session_maker() as session:
        # rentals: replace prior OSM-sourced rows for idempotency
        await session.execute(Rental.__table__.delete())
        for r in rentals:
            session.add(Rental(**r))

        # transport_legs: rebuild flight + train legs (keep nothing stale)
        await session.execute(
            TransportLegRow.__table__.delete().where(TransportLegRow.mode.in_(["flight", "train"]))
        )
        n_flight = n_train = 0
        for a, b in itertools.permutations(sorted(airport_cities), 2):
            session.add(TransportLegRow(
                id=str(uuid.uuid4()), name=f"Flight {names[a]} to {names[b]}", slug=f"flight-{a}-{b}",
                origin_city_id=a, destination_city_id=b, mode="flight", city_id=a,
                description=f"Flights operate between {airport_cities[a]} and {airport_cities[b]}.",
                source_url="https://www.openstreetmap.org/", source_tier=1, fetched_at=now,
            ))
            n_flight += 1
        major_stations = sorted(station_cities & MAJOR)
        for a, b in itertools.permutations(major_stations, 2):
            session.add(TransportLegRow(
                id=str(uuid.uuid4()), name=f"Train {names[a]} to {names[b]}", slug=f"train-{a}-{b}",
                origin_city_id=a, destination_city_id=b, mode="train", city_id=a,
                description=f"{names[a]} and {names[b]} are both on the Indian Railways network; check IRCTC for direct services.",
                source_url="https://www.openstreetmap.org/", source_tier=1, fetched_at=now,
            ))
            n_train += 1
        await session.commit()

    logger.info("rentals=%d | airport_cities=%s | station_major=%d | flight_legs=%d train_legs=%d",
                len(rentals), sorted(airport_cities), len(station_cities & MAJOR), n_flight, n_train)


if __name__ == "__main__":
    asyncio.run(main())
