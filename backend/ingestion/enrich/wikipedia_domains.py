"""Fill previously-empty KB domains from Wikipedia's editor-curated category
lists + the Wikidata query service -- every row carries its real source URL,
description (the page's own extract), and image (the page's own thumbnail).
Nothing is authored from memory: the facts are Wikipedia's / Wikidata's.

Domains filled here:
  * dishes            <- Category:Rajasthani cuisine
  * culture_elements  <- Category:Folk dances of Rajasthan + Culture of Rajasthan
  * regions           <- Category:Regions of Rajasthan
  * film_locations    <- Wikidata P915 (filming location) within Rajasthan

Two-phase (list category -> fetch each page summary), so it's a standalone
polite script rather than a single-phase Source. Idempotent: the loader upserts
by name, so a rerun refreshes rather than duplicates.
"""
import asyncio
import json
import logging
import re
import urllib.parse
from datetime import datetime, timezone

from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

WIKI_API = "https://en.wikipedia.org/w/api.php"
WDQS = "https://query.wikidata.org/sparql"

# (category, table, kind-or-None). kind is only written where the model has a
# `kind` column (none of dishes/culture/regions do -- kept for record clarity).
CATEGORIES = [
    ("Rajasthani cuisine", "dishes", None),
    ("Folk dances of Rajasthan", "culture_elements", "folk_dance"),
    ("Culture of Rajasthan", "culture_elements", "culture"),
    ("Regions of Rajasthan", "regions", None),
    ("Palaces in Rajasthan", "royal_experiences", "palace"),
    ("Stepwells in Rajasthan", "offbeat_sites", "stepwell"),
]

# Meta/list/root pages that are members of these categories but aren't real
# entities. Skipped rather than ingested as bogus rows.
_SKIP_RE = re.compile(
    r"^(List of|Culture of|Architecture of|Tourism in|Cuisine of|Outline of|Index of)",
    re.I,
)


# Wikipedia's API policy rate-limits bots hard; a descriptive UA + generous
# 429 handling + BATCHED queries (many titles per call) keep us well within it.
_UA = "RajasthanPlannerBot/0.1 (KB build; contact: harshitaktl@gmail.com)"


async def _get_json(client, url, retries: int = 4, headers: dict | None = None) -> dict:
    hdrs = {"User-Agent": _UA, **(headers or {})}
    delay = 5.0
    for attempt in range(retries):
        resp = await client.get(url, check_robots=False, headers=hdrs)
        if resp.status_code == 429:
            wait = float(resp.headers.get("retry-after", delay))
            logger.warning("wikipedia 429, waiting %.0fs (attempt %d)", wait, attempt + 1)
            await asyncio.sleep(wait)
            delay *= 2
            continue
        resp.raise_for_status()
        return json.loads(resp.text)
    raise RuntimeError(f"wikipedia rate-limited after {retries} attempts: {url}")


async def _category_members(client, category: str) -> list[str]:
    url = (
        f"{WIKI_API}?action=query&list=categorymembers&cmtitle="
        + urllib.parse.quote("Category:" + category)
        + "&cmlimit=500&cmtype=page&format=json"
    )
    data = await _get_json(client, url)
    return [m["title"] for m in data.get("query", {}).get("categorymembers", [])]


async def _page_details(client, titles: list[str]) -> dict[str, dict]:
    """Batched: one MediaWiki query for up to ~20 titles returns extract +
    coordinates + thumbnail + canonical URL for each. ~15x fewer requests than
    per-page REST calls, so we stay under the rate limit."""
    out: dict[str, dict] = {}
    for i in range(0, len(titles), 20):
        batch = titles[i:i + 20]
        url = (
            f"{WIKI_API}?action=query&format=json&redirects=1"
            "&prop=extracts|coordinates|pageimages|info"
            "&exintro=1&explaintext=1&piprop=thumbnail&pithumbsize=800&inprop=url"
            "&titles=" + urllib.parse.quote("|".join(batch))
        )
        data = await _get_json(client, url)
        for page in data.get("query", {}).get("pages", {}).values():
            if "missing" in page or not page.get("title"):
                continue
            out[page["title"]] = page
    return out


def _record_from_page(table: str, page: dict, fetched_at) -> NormalizedRecord | None:
    title = page.get("title")
    extract = (page.get("extract") or "").strip()
    if not title or not extract or "may refer to" in extract[:60].lower():
        return None
    data = {
        "name": title,
        "description": extract[:600],
        "source_url": page.get("fullurl") or f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title)}",
        "source_tier": 1,
        "fetched_at": fetched_at,
    }
    coords = page.get("coordinates")
    if coords:
        data["geo_lat"] = coords[0].get("lat")
        data["geo_lon"] = coords[0].get("lon")
    thumb = page.get("thumbnail", {}).get("source")
    if thumb:
        data["media"] = [thumb]
    return NormalizedRecord(table_name=table, data=data)


async def _film_locations(client, fetched_at) -> list[NormalizedRecord]:
    q = """SELECT ?loc ?locLabel ?coord (GROUP_CONCAT(DISTINCT ?filmLabel; separator=", ") AS ?films) WHERE {
      ?film wdt:P31 wd:Q11424 . ?film wdt:P915 ?loc .
      ?loc wdt:P131* wd:Q1437 .
      OPTIONAL { ?loc wdt:P625 ?coord . }
      ?film rdfs:label ?filmLabel . FILTER(LANG(?filmLabel)="en")
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
    } GROUP BY ?loc ?locLabel ?coord LIMIT 200"""
    url = f"{WDQS}?format=json&query=" + urllib.parse.quote(q)
    try:
        data = await _get_json(client, url, headers={"Accept": "application/sparql-results+json"})
    except Exception as exc:
        logger.warning("film-locations query failed: %s", exc)
        return []

    out = []
    for r in data.get("results", {}).get("bindings", []):
        name = r.get("locLabel", {}).get("value")
        films = r.get("films", {}).get("value", "")
        if not name or name.startswith("Q") or name == "Rajasthan":
            continue
        qid = r.get("loc", {}).get("value", "")
        d = {
            "name": name,
            "description": f"Filming location featured in: {films}." if films else None,
            "source_url": qid or WDQS,
            "source_tier": 1,
            "fetched_at": fetched_at,
        }
        coord = r.get("coord", {}).get("value", "")
        if coord.startswith("Point("):
            parts = coord[6:-1].split()
            if len(parts) == 2:
                d["geo_lon"], d["geo_lat"] = float(parts[0]), float(parts[1])
        out.append(NormalizedRecord(table_name="film_locations", data=d))
    return out


async def main() -> None:
    fetched_at = datetime.now(timezone.utc)
    client = PoliteClient()
    by_table: dict[str, list[NormalizedRecord]] = {}

    try:
        for category, table, _kind in CATEGORIES:
            titles = [t for t in await _category_members(client, category) if not _SKIP_RE.match(t)]
            logger.info("category %-30s -> %d pages", category, len(titles))
            pages = await _page_details(client, titles)
            for page in pages.values():
                rec = _record_from_page(table, page, fetched_at)
                if rec:
                    by_table.setdefault(table, []).append(rec)

        films = await _film_locations(client, fetched_at)
        if films:
            by_table.setdefault("film_locations", []).extend(films)
    finally:
        await client.close()

    # De-dup within a table by name (Culture + Folk-dance categories overlap).
    async with async_session_maker() as session:
        for table, recs in by_table.items():
            seen: set[str] = set()
            uniq = []
            for r in recs:
                key = r.data["name"].lower()
                if key not in seen:
                    seen.add(key)
                    uniq.append(r)
            loader = Loader(session, f"wikipedia_domains_{table}")
            await loader.load(uniq)
            logger.info("loaded %d rows into %s", len(uniq), table)


if __name__ == "__main__":
    asyncio.run(main())
