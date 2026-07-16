"""
Reddit's r/travel etc. return a persistent 403 Blocked (confirmed again live -
same known issue from the original Phase 2 attempt). Wikivoyage's per-city
pages already carry a real, well-structured "Stay safe" section (cached in
data/raw/wikivoyage/ from the wikivoyage source's own live fetches) with
named scam patterns (e.g. Jaipur's "The gem scam"). This is a legitimate
"claim distiller" substitute per §4.4(c): real cached source text, condensed
into one-line intel notes, each citing its real wikivoyage source_url.
"""
import asyncio
import glob
import gzip
import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import ScamPattern
from app.db.session import async_session_maker
from ingestion.core.llm import LLMEnricher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CITIES = {
    "jaipur": "Jaipur",
    "udaipur": "Udaipur",
    "jodhpur": "Jodhpur",
    "jaisalmer": "Jaisalmer",
    "pushkar": "Pushkar",
    "bundi": "Bundi",
    "ranthambore": "Ranthambore_National_Park",
    "mandawa": "Mandawa",
}

NON_SCAM_HEADERS = {
    "hospitals", "police", "emergency", "emergency numbers", "fire",
    "ambulance", "cope", "respect", "consulates", "embassies",
}

WIKITEXT_JUNK = re.compile(r"\{\{.*?\}\}|\[\[(?:[^\]|]*\|)?([^\]]*)\]\]|'{2,}")


def clean_wikitext(text: str) -> str:
    text = WIKITEXT_JUNK.sub(lambda m: m.group(1) or "", text)
    text = re.sub(r"\n+", " ", text).strip()
    return text


def extract_stay_safe_sections() -> list[dict]:
    sections = []
    for city_id, page_title in CITIES.items():
        files = sorted(glob.glob("data/raw/wikivoyage/*/*.json.gz"))
        for f in files:
            with gzip.open(f) as fh:
                raw = json.load(fh)
            if page_title not in raw.get("url", ""):
                continue
            try:
                data = json.loads(raw["body"])
            except json.JSONDecodeError:
                continue
            pages = data.get("query", {}).get("pages", {})
            for page in pages.values():
                if "revisions" not in page:
                    continue
                content = page["revisions"][0]["slots"]["main"]["*"]
                m = re.search(r"==\s*Stay safe\s*==(.*?)(?=\n==[^=]|\Z)", content, re.DOTALL | re.IGNORECASE)
                if not m:
                    continue
                body = m.group(1)

                subsections = list(re.finditer(r"===\s*(.+?)\s*===\n(.*?)(?=\n===|\Z)", body, re.DOTALL))
                if subsections:
                    for sm in subsections:
                        title, text = sm.group(1).strip(), sm.group(2).strip()
                        if title.lower() in NON_SCAM_HEADERS or len(text) < 60:
                            continue
                        sections.append({
                            "city_id": city_id,
                            "page_title": page_title,
                            "title": title,
                            "text": clean_wikitext(text)[:1500],
                        })

                # Also split the un-subsectioned intro/bullets into individual
                # candidate patterns - Wikivoyage's Stay safe prose typically
                # packs several distinct warnings into one paragraph or a
                # bullet list, each worth its own row.
                intro = body.split("===")[0]
                bullets = re.findall(r"^\*\s*(.+)$", intro, re.MULTILINE)
                chunks = bullets if bullets else [p.strip() for p in intro.split("\n\n") if p.strip()]

                for i, chunk in enumerate(chunks):
                    cleaned = clean_wikitext(chunk)
                    if len(cleaned) < 60:
                        continue
                    if re.search(r"(police|fire|ambulance)\s*-\s*[\d+]", cleaned, re.IGNORECASE):
                        continue
                    if "see also" in cleaned.lower():
                        continue
                    sections.append({
                        "city_id": city_id,
                        "page_title": page_title,
                        "title": f"{page_title.replace('_', ' ')} safety note {i + 1}",
                        "text": cleaned[:1500],
                    })
    return sections


async def main():
    enricher = LLMEnricher()
    sections = extract_stay_safe_sections()
    logger.info(f"Found {len(sections)} candidate scam/safety sections across {len(CITIES)} cities.")

    async with async_session_maker() as session:
        existing_slugs = set(
            (await session.execute(select(ScamPattern.slug))).scalars().all()
        )
        added = 0
        for s in sections:
            slug = re.sub(r"[^a-z0-9]+", "-", s["title"].lower()).strip("-")
            slug = f"{s['city_id']}-{slug}-scam"
            if slug in existing_slugs:
                continue
            try:
                one_liner = await enricher.rewrite_prose(s["text"])
            except Exception as e:
                logger.warning(f"Rewrite failed for {s['title']}: {e}")
                one_liner = s["text"][:280]

            existing_slugs.add(slug)
            row = ScamPattern(
                name=s["title"][:200],
                slug=slug,
                city_id=s["city_id"],
                description=one_liner,
                source_url=f"https://en.wikivoyage.org/wiki/{s['page_title']}#Stay_safe",
                source_tier=2,
                fetched_at=datetime.now(timezone.utc),
            )
            session.add(row)
            added += 1
            logger.info(f"[{added}] {row.name} ({row.city_id}): {one_liner}")

        await session.commit()
        logger.info(f"Inserted {added} scam_patterns rows.")


if __name__ == "__main__":
    asyncio.run(main())
