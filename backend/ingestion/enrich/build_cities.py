"""Ensure every city_id referenced by the KB's entities has a real, populated
`cities` row -- the missing-cities gap is what made live plans degenerate to
"no destinations available", 0 days (PROGRESS.md prod bug #1).

Field sourcing (nothing invented):
  * geo_lat/lon : median of the city's own ingested entity coordinates
                  (a real centroid derived from real points), with a Wikipedia
                  coordinate as fallback.
  * name/description/media : the city's Wikipedia page summary (real extract +
                  thumbnail), fetched politely.
  * ideal_nights : DERIVED from schedulable content volume (attractions +
                  experiences + viewpoints), clamped 1..4. A transparent
                  heuristic, recorded as such in provenance -- not a claimed
                  fact. Routing already treats it as soft (`ideal_nights or 2`).

Idempotent: upserts by id; a rerun refreshes fields it can improve.
"""
import asyncio
import logging
import statistics
import urllib.parse
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db.models import Attraction, City, Experience, Restaurant, Stay, Viewpoint
from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord
from ingestion.enrich.wikipedia_domains import _page_details

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CONTENT_MODELS = [Attraction, Experience, Viewpoint]
GEO_MODELS = [Attraction, Stay, Restaurant, Viewpoint, Experience]


def _title_from_id(city_id: str) -> str:
    return city_id.replace("_", " ").title()


async def main() -> None:
    fetched_at = datetime.now(timezone.utc)

    async with async_session_maker() as session:
        # Distinct city_ids referenced anywhere.
        referenced: set[str] = set()
        for model in GEO_MODELS:
            rows = (await session.execute(select(model.city_id).where(model.city_id.is_not(None)))).all()
            referenced.update(r[0] for r in rows if r[0])

        existing = {c.id: c for c in (await session.execute(select(City))).scalars().all()}
        logger.info("%d referenced city_ids, %d existing city rows", len(referenced), len(existing))

        # Per-city geo centroid + schedulable content count (real signals).
        centroids: dict[str, tuple[float, float]] = {}
        content_counts: dict[str, int] = {}
        for city_id in referenced:
            lats, lons = [], []
            for model in GEO_MODELS:
                pts = (await session.execute(
                    select(model.geo_lat, model.geo_lon).where(
                        model.city_id == city_id, model.geo_lat.is_not(None)
                    )
                )).all()
                for la, lo in pts:
                    lats.append(la)
                    lons.append(lo)
            if lats:
                centroids[city_id] = (statistics.median(lats), statistics.median(lons))

            total = 0
            for model in CONTENT_MODELS:
                total += (await session.execute(
                    select(func.count()).select_from(model).where(model.city_id == city_id)
                )).scalar_one()
            content_counts[city_id] = total

    # Batch-fetch every city's Wikipedia page in one go (case-insensitive
    # title lookup, since redirects may re-case the title).
    names = {cid: (existing[cid].name if cid in existing else _title_from_id(cid)) for cid in referenced}
    client = PoliteClient()
    try:
        pages = await _page_details(client, sorted(set(names.values())))
    finally:
        await client.close()
    pages_ci = {t.lower(): p for t, p in pages.items()}

    records: list[NormalizedRecord] = []
    for city_id in sorted(referenced):
        prior = existing.get(city_id)
        name = names[city_id]
        page = pages_ci.get(name.lower())

        data: dict = {
            "id": city_id,
            "name": name,
            "slug": city_id,
            "source_tier": 1,
            "fetched_at": fetched_at,
        }

        # geo: centroid preferred (real, from this city's own POIs).
        if city_id in centroids:
            data["geo_lat"], data["geo_lon"] = centroids[city_id]
        elif page and page.get("coordinates"):
            data["geo_lat"] = page["coordinates"][0].get("lat")
            data["geo_lon"] = page["coordinates"][0].get("lon")

        if page and (page.get("extract") or "").strip():
            data["description"] = page["extract"][:600]
            data["source_url"] = page.get("fullurl")
            if page.get("thumbnail", {}).get("source"):
                data["media"] = [page["thumbnail"]["source"]]
        if not data.get("source_url"):
            data["source_url"] = (prior.source_url if prior else None) or (
                "https://en.wikipedia.org/wiki/" + urllib.parse.quote(name.replace(" ", "_"))
            )

        # ideal_nights: transparent content-volume heuristic, clamped 1..4.
        units = content_counts.get(city_id, 0)
        ideal = max(1, min(4, round(units / 8) or 1))
        data["ideal_nights"] = ideal
        data["provenance"] = {
            "ideal_nights_basis": f"derived: {units} schedulable units -> {ideal} nights (heuristic)",
            "geo_basis": "entity centroid" if city_id in centroids else "wikipedia",
        }
        records.append(NormalizedRecord(table_name="cities", data=data))

    async with async_session_maker() as session:
        loader = Loader(session, "build_cities")
        await loader.load(records)
        logger.info("upserted %d city rows (added=%d updated=%d)",
                    len(records), loader.records_added, loader.records_updated)


if __name__ == "__main__":
    asyncio.run(main())
