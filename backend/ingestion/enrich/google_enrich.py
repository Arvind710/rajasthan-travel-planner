"""Fill the empty agent-critical columns from Google Places -- the biggest
lever for plan quality (the Itinerary/Food/Budget agents read fields that were
~0% populated).

Two tiers (per the approved scope):
  * CHEAP (Text Search, every attraction/restaurant/stay): rating -> crowd_class
    + confidence(quality), user_ratings_total, price_level -> price_band,
    google_place_id (for the details pass). One call/entity.
  * FULL (Place Details, top sights per city by review volume): opening_hours
    -> `open_on` (closed-day avoidance), wheelchair_accessible_entrance ->
    `wheelchair_accessible`, editorial_summary -> description.

Every value is a real Google fact; derived mappings (crowd_class from review
count) are transparent. Cached to data/raw/google_enrich/ (re-runs are free)
and resumable (an entity with google_place_id already in provenance is skipped
on the cheap pass).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from rapidfuzz import fuzz
from sqlalchemy import select

from app.db.models import Attraction, City, Restaurant, Stay
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

RAW = Path("data/raw/google_enrich")
TS = "https://maps.googleapis.com/maps/api/place/textsearch/json?query={q}&region=in&key={k}"
DETAILS = ("https://maps.googleapis.com/maps/api/place/details/json?place_id={pid}"
           "&fields=opening_hours,wheelchair_accessible_entrance,editorial_summary&key={k}")
PRICE_BAND = {0: "budget", 1: "budget", 2: "mid_range", 3: "premium", 4: "splurge"}
TOP_PER_CITY = 15


def _crowd_class(reviews: int) -> str:
    if reviews >= 15000:
        return "iconic"
    if reviews >= 4000:
        return "high"
    if reviews >= 800:
        return "normal"
    return "low"


def _get(url: str, cache_key: str) -> dict | None:
    RAW.mkdir(parents=True, exist_ok=True)
    p = RAW / f"{cache_key}.json"
    if p.exists():
        return json.loads(p.read_text())
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            d = json.load(r)
    except Exception as exc:
        logger.warning("google fetch error: %s", exc)
        return None
    if d.get("status") in ("OK", "ZERO_RESULTS"):
        p.write_text(json.dumps(d))
        return d
    logger.warning("google status %s: %s", d.get("status"), d.get("error_message", "")[:80])
    return None


def _best_match(results: list[dict], name: str) -> dict | None:
    """Among results whose name reasonably matches, pick the one with the MOST
    reviews -- the canonical POI (e.g. "Amber Fort", 100k reviews) over a
    sub-listing ("Amber Fort Light and Sound Show", <1k)."""
    scored = []
    for r in results[:6]:
        s = fuzz.token_set_ratio(name.lower(), (r.get("name") or "").lower())
        if s >= 60:
            scored.append((r.get("user_ratings_total", 0) or 0, r))
    if scored:
        return max(scored, key=lambda x: x[0])[1]
    return results[0] if results else None


def _open_on_from_weekday(weekday_text: list[str]) -> list[str] | None:
    """Google weekday_text -> list of open weekday abbrevs the itinerary reads
    (a day absent from `open_on` is treated as closed)."""
    if not weekday_text:
        return None
    days = {"monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu",
            "friday": "fri", "saturday": "sat", "sunday": "sun"}
    open_days = []
    for line in weekday_text:
        for full, abbr in days.items():
            if line.lower().startswith(full):
                if "closed" not in line.lower():
                    open_days.append(abbr)
    # only meaningful if at least one day is actually closed (else no constraint)
    return open_days if 0 < len(open_days) < 7 else None


async def _cheap_pass(session, model, key) -> int:
    names = {c.id: c.name for c in (await session.execute(select(City))).scalars().all()}
    rows = (await session.execute(select(model))).scalars().all()
    n = 0
    for e in rows:
        prov = e.provenance if isinstance(e.provenance, dict) else {}
        if prov.get("google_place_id"):
            continue
        city = names.get(e.city_id, "Rajasthan")
        q = urllib.parse.quote(f"{e.name} {city} Rajasthan")
        ck = hashlib.sha1(f"ts:{e.name}:{e.city_id}".encode()).hexdigest()
        d = _get(TS.format(q=q, k=key), ck)
        if not d:
            continue
        m = _best_match(d.get("results", []), e.name)
        if not m:
            continue
        rating = m.get("rating")
        reviews = m.get("user_ratings_total", 0) or 0
        price_level = m.get("price_level")
        prov = {**prov, "google_place_id": m.get("place_id"), "google_reviews": reviews}
        if rating is not None:
            prov["google_rating"] = rating
            e.confidence = rating
        e.provenance = prov
        if model is Attraction:
            kd = dict(e.kind_data or {})
            kd["crowd_class"] = _crowd_class(reviews)
            if rating is not None:
                kd["google_rating"] = rating
            e.kind_data = kd
        if price_level is not None and model in (Restaurant, Stay):
            e.price_band = PRICE_BAND.get(price_level)
        n += 1
        if n % 100 == 0:
            await session.commit()
            logger.info("  %s cheap: %d enriched", model.__tablename__, n)
    await session.commit()
    return n


async def _details_pass(session, key) -> int:
    """Top sights per city (by google_reviews) get full Place Details."""
    rows = (await session.execute(select(Attraction).where(Attraction.city_id.is_not(None)))).scalars().all()
    by_city: dict[str, list] = {}
    for a in rows:
        prov = a.provenance if isinstance(a.provenance, dict) else {}
        if prov.get("google_place_id"):
            by_city.setdefault(a.city_id, []).append((prov.get("google_reviews", 0), a))
    n = 0
    for city_id, lst in by_city.items():
        lst.sort(key=lambda x: -(x[0] or 0))
        for _reviews, a in lst[:TOP_PER_CITY]:
            prov = a.provenance
            pid = prov["google_place_id"]
            ck = hashlib.sha1(f"det:{pid}".encode()).hexdigest()
            d = _get(DETAILS.format(pid=urllib.parse.quote(pid), k=key), ck)
            if not d or not d.get("result"):
                continue
            res = d["result"]
            kd = dict(a.kind_data or {})
            open_on = _open_on_from_weekday((res.get("opening_hours") or {}).get("weekday_text"))
            if open_on:
                kd["open_on"] = open_on
            if "wheelchair_accessible_entrance" in res:
                kd["wheelchair_accessible"] = bool(res["wheelchair_accessible_entrance"])
            a.kind_data = kd
            summ = (res.get("editorial_summary") or {}).get("overview")
            if summ and not (a.description or "").strip():
                a.description = summ[:600]
            n += 1
        await session.commit()
        logger.info("  details: city %s done (%d total)", city_id, n)
    return n


async def main() -> None:
    key = os.environ["GOOGLE_MAPS_API_KEY"]
    async with async_session_maker() as session:
        for model in (Attraction, Restaurant, Stay):
            c = await _cheap_pass(session, model, key)
            logger.info("CHEAP %s: %d enriched", model.__tablename__, c)
        d = await _details_pass(session, key)
        logger.info("DETAILS: %d top-sight attractions enriched", d)


if __name__ == "__main__":
    asyncio.run(main())
