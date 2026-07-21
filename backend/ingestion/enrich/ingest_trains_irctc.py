"""Populate real train services into `transport_legs` via the IRCTC1 RapidAPI
("Trains Between Stations"). Replaces the generic "both on the network" note
with actual train numbers/names/run-days for the tourist-circuit pairs.

Free-tier-friendly: a curated set of high-value directed pairs, each response
cached to data/raw/irctc/ so re-runs cost nothing, and a clean stop on quota
(429). Station codes are public Indian Railways codes (a factual constant, like
the airport IATA codes).
"""
import asyncio
import gzip
import json
import logging
import os
import urllib.parse
import urllib.request
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.db.models import City
from app.db.models import TransportLeg as TransportLegRow
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HOST = "irctc1.p.rapidapi.com"
RAW = Path("data/raw/irctc")
JOURNEY_DATE = (date.today() + timedelta(days=15)).isoformat()
MAX_TRAINS_PER_LEG = 4

# Public Indian Railways station codes for the KB cities that are real rail hubs.
STATION = {
    "jaipur": "JP", "udaipur": "UDZ", "jodhpur": "JU", "jaisalmer": "JSM",
    "ajmer": "AII", "bikaner": "BKN", "kota": "KOTA", "chittorgarh": "COR",
    "bharatpur": "BTE", "alwar": "AWR", "bundi": "BUDI", "mount_abu": "ABR",
    "sawai_madhopur": "SWM",
}
# Curated high-value directed pairs (tourist-circuit legs people actually take).
PAIRS = [
    ("jaipur", "udaipur"), ("udaipur", "jaipur"),
    ("jaipur", "jodhpur"), ("jodhpur", "jaipur"),
    ("jaipur", "jaisalmer"), ("jaisalmer", "jaipur"),
    ("jaipur", "ajmer"), ("ajmer", "jaipur"),
    ("jaipur", "bikaner"), ("bikaner", "jaipur"),
    ("jaipur", "kota"), ("kota", "jaipur"),
    ("jaipur", "alwar"), ("jaipur", "bharatpur"),
    ("jodhpur", "jaisalmer"), ("jaisalmer", "jodhpur"),
    ("jodhpur", "udaipur"), ("udaipur", "jodhpur"),
    ("udaipur", "chittorgarh"), ("chittorgarh", "udaipur"),
    ("udaipur", "ajmer"), ("jodhpur", "bikaner"),
    ("ajmer", "udaipur"), ("jaisalmer", "bikaner"),
]


def _cache_path(a: str, b: str) -> Path:
    return RAW / f"{a}_{b}_{JOURNEY_DATE}.json.gz"


def _fetch(a_code: str, b_code: str) -> dict | None:
    key = os.environ["RAPIDAPI_KEY"]
    url = (f"https://{HOST}/api/v3/trainBetweenStations?"
           f"fromStationCode={a_code}&toStationCode={b_code}&dateOfJourney={JOURNEY_DATE}")
    req = urllib.request.Request(url, headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


async def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        names = {c.id: c.name for c in (await session.execute(select(City))).scalars().all()}

    rows: list[dict] = []
    quota_hit = False
    for a, b in PAIRS:
        if a not in STATION or b not in STATION:
            continue
        cache = _cache_path(a, b)
        data = None
        if cache.exists():
            data = json.loads(gzip.open(cache, "rt").read())
        elif not quota_hit:
            try:
                data = _fetch(STATION[a], STATION[b])
                gzip.open(cache, "wt").write(json.dumps(data))
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    logger.warning("IRCTC quota hit (429) -- stopping, keeping cached pairs")
                    quota_hit = True
                else:
                    logger.warning("IRCTC %s->%s HTTP %s", a, b, e.code)
            except Exception as e:
                logger.warning("IRCTC %s->%s error %s", a, b, e)
        if not data or not data.get("status"):
            continue
        trains = data.get("data") or []
        for t in trains[:MAX_TRAINS_PER_LEG]:
            num, tname = t.get("train_number"), t.get("train_name")
            if not num or not tname:
                continue
            run = ", ".join(t.get("run_days", []) or [])
            dep, arr = t.get("from_std", ""), t.get("to_std", "")
            desc = f"{tname} (#{num}) {names[a]}→{names[b]}"
            if dep and arr:
                desc += f", dep {dep} arr {arr}"
            if run:
                desc += f"; runs {run}"
            rows.append({
                "id": str(uuid.uuid4()), "name": f"{tname} (#{num})", "slug": f"train-{num}-{a}-{b}"[:180],
                "origin_city_id": a, "destination_city_id": b, "mode": "train", "city_id": a,
                "description": desc + ".", "source_url": "https://www.irctc.co.in/nget/train-search",
                "source_tier": 2, "fetched_at": now,
            })

    async with async_session_maker() as session:
        # Replace generic OSM train legs with the real IRCTC services where we
        # have them; leave flight legs untouched.
        served = {(r["origin_city_id"], r["destination_city_id"]) for r in rows}
        if served:
            existing = (await session.execute(
                select(TransportLegRow).where(TransportLegRow.mode == "train")
            )).scalars().all()
            for e in existing:
                if (e.origin_city_id, e.destination_city_id) in served:
                    await session.delete(e)
            for r in rows:
                session.add(TransportLegRow(**r))
            await session.commit()
    logger.info("IRCTC: %d real train services across %d directed pairs (quota_hit=%s)",
                len(rows), len({(r['origin_city_id'], r['destination_city_id']) for r in rows}), quota_hit)


if __name__ == "__main__":
    asyncio.run(main())
