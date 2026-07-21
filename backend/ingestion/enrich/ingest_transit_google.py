"""Enrich inter-city bus/train legs with REAL operators + times from the Google
Directions API (mode=transit) -- upgrades the generic "RSRTC connects X and Y"
notes into actual services (e.g. "Gajraj Travels bus dep 21:40 arr 03:35, ~6h").

Directions transit covers Indian intercity bus/rail well. A representative
route per major directed pair; cached (re-runs free). Legs get source_tier 3
and a google-directions source_url; existing bus/train legs for a pair remain
as fallback where Directions has no data.
"""
import asyncio
import hashlib
import json
import logging
import os
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.db.models import City
from app.db.models import TransportLeg as TransportLegRow
from app.db.session import async_session_maker
from ingestion.enrich.ingest_trains_irctc import PAIRS  # reuse the curated major pairs

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

RAW = Path("data/raw/google_directions")
DIRECTIONS = ("https://maps.googleapis.com/maps/api/directions/json?origin={o}&destination={d}"
              "&mode=transit&alternatives=true&region=in&key={k}")
RAIL = {"HEAVY_RAIL", "RAIL", "COMMUTER_TRAIN", "HIGH_SPEED_TRAIN", "LONG_DISTANCE_TRAIN", "METRO_RAIL", "MONORAIL", "SUBWAY", "TRAM"}


def _get(url: str, ck: str) -> dict | None:
    RAW.mkdir(parents=True, exist_ok=True)
    p = RAW / f"{ck}.json"
    if p.exists():
        return json.loads(p.read_text())
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            d = json.load(r)
    except Exception as exc:
        logger.warning("directions error: %s", exc)
        return None
    if d.get("status") in ("OK", "ZERO_RESULTS"):
        p.write_text(json.dumps(d))
        return d
    logger.warning("directions status %s", d.get("status"))
    return None


async def main() -> None:
    key = os.environ["GOOGLE_MAPS_API_KEY"]
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        names = {c.id: c.name for c in (await session.execute(select(City))).scalars().all()}

        # clear prior google-directions legs (idempotent)
        for e in (await session.execute(
            select(TransportLegRow).where(TransportLegRow.source_url.like("%google.com/maps/dir%"))
        )).scalars().all():
            await session.delete(e)

        added = 0
        seen: set[tuple] = set()
        for a, b in PAIRS:
            if a not in names or b not in names:
                continue
            o = urllib.parse.quote(f"{names[a]}, Rajasthan")
            d = urllib.parse.quote(f"{names[b]}, Rajasthan")
            data = _get(DIRECTIONS.format(o=o, d=d, k=key), hashlib.sha1(f"{a}_{b}".encode()).hexdigest())
            if not data:
                continue
            for route in data.get("routes", [])[:2]:
                leg = route["legs"][0]
                for step in leg.get("steps", []):
                    td = step.get("transit_details")
                    if not td:
                        continue
                    line = td.get("line", {})
                    vtype = (line.get("vehicle", {}) or {}).get("type", "")
                    mode = "train" if vtype in RAIL else "bus"
                    agency = (line.get("agencies", [{}]) or [{}])[0].get("name") or line.get("name") or "Operator"
                    dep = td.get("departure_time", {}).get("text", "")
                    arr = td.get("arrival_time", {}).get("text", "")
                    key_t = (a, b, mode, agency)
                    if key_t in seen:
                        continue
                    seen.add(key_t)
                    desc = (f"{agency} {mode} {names[a]}→{names[b]}"
                            + (f", dep {dep} arr {arr}" if dep and arr else "")
                            + f" (~{step.get('duration',{}).get('text','')}). Source: Google Directions transit.")
                    session.add(TransportLegRow(
                        id=str(uuid.uuid4()), name=f"{agency} ({mode})"[:180], slug=f"gdir-{mode}-{a}-{b}-{uuid.uuid4().hex[:6]}",
                        origin_city_id=a, destination_city_id=b, mode=mode, city_id=a,
                        description=desc[:600],
                        source_url=f"https://www.google.com/maps/dir/{names[a]}/{names[b]}",
                        source_tier=3, fetched_at=now,
                    ))
                    added += 1
        await session.commit()
        logger.info("google-directions transit legs added: %d", added)


if __name__ == "__main__":
    asyncio.run(main())
