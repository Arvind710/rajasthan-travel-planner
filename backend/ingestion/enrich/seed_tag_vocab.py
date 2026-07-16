"""
Phase 1 §4.1 spec'd tag_vocab as "an enum-checked tag vocabulary table (seed
~60 tags)". Only 6 were ever seeded (photogenic, romantic, luxury, iconic,
crowded, authentic) - this brings it up to the full vocabulary the taste
scoring engine (app/dal/scoring.py) and the dial adjustments it documents
(iconic/offbeat, luxury/polished vs authentic/immersive, crowded-*) actually
need. Idempotent: upserts by primary key, safe to rerun.
"""
import asyncio

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import TagVocab
from app.db.session import async_session_maker

TAGS: dict[str, str] = {
    # Scoring-engine-referenced (app/dal/scoring.py dial adjustments)
    "iconic": "Famous, must-see sight",
    "offbeat": "Hidden gem, off the well-trodden circuit",
    "luxury": "High-end, polished comfort",
    "polished": "Refined, professionally curated experience",
    "authentic": "Raw, local, unpolished immersion",
    "immersive": "Deep local engagement over passive sightseeing",
    "crowded": "Typically busy with tourists",
    "crowded-early": "Busy unless visited early morning",
    # Mood / occasion
    "romantic": "Suited to couples, honeymoons, anniversaries",
    "royal": "Palace, princely-state heritage",
    "photogenic": "Strong visual/photography appeal",
    "sunset": "Best experienced at sunset",
    "sunrise": "Best experienced at sunrise",
    "haunted": "Reputed ghost stories or eerie history",
    "film-location": "Featured in a notable film or show",
    "quirky": "Unusual, surprising, novelty appeal",
    "spiritual": "Temple, shrine, or pilgrimage significance",
    "artisan": "Craft-making, workshops, textiles",
    # Traveller-fit
    "kid-friendly": "Suitable and engaging for children",
    "senior-easy": "Low physical strain, minimal stairs/walking",
    "wheelchair-accessible": "Step-free or ramp access available",
    "solo-female-safe": "Well-lit, well-reviewed, verified for solo women",
    "family-friendly": "Good for multi-generation groups",
    "honeymoon": "Popular honeymoon/couple pick",
    "jain-reliable": "Reliable Jain (onion/garlic-free) food options",
    "budget-friendly": "Low cost relative to category",
    # Activity / interest (mirrors app/models/traveller.py Interest enum)
    "adventure": "Physically active or thrill-seeking",
    "wildlife": "Wildlife spotting or safari",
    "birdwatching": "Notable for bird species/sightings",
    "trekking": "Walking/hiking-based activity",
    "cycling": "Cycling route or tour",
    "boating": "Boat ride or water activity",
    "camel-safari": "Camel-based desert experience",
    "jeep-safari": "Jeep/4x4-based excursion",
    "desert": "Dune or arid desert-landscape setting",
    "rural-life": "Village or countryside experience",
    "shopping": "Notable for markets/retail",
    "textiles": "Block-print, bandhani, or fabric crafts",
    "pottery": "Blue pottery or ceramics",
    "gems-jewelry": "Gem or jewellery trade/craft",
    "street-food": "Street-food-forward dining",
    "fine-dining": "Upscale, formal dining",
    "rooftop": "Rooftop setting",
    "nightlife": "Bars, lounges, evening entertainment",
    "cultural-show": "Folk dance/music performance",
    "wellness": "Spa, yoga, or ayurveda offering",
    # Architecture / heritage typology
    "fort": "Fort or citadel",
    "palace": "Palace or royal residence",
    "haveli": "Ornately carved heritage mansion",
    "stepwell": "Stepwell (baoli) architecture",
    "temple": "Temple or shrine",
    "cenotaph": "Chhatri / memorial cenotaph",
    "museum": "Museum or curated exhibit",
    "lake-view": "Overlooks a lake",
    "fort-view": "Overlooks a fort",
    # Practical / seasonal / access
    "monsoon-friendly": "Good during the monsoon season",
    "winter-only": "Only practical/open in cooler months",
    "summer-friendly": "Tolerable or notable during peak summer heat",
    "drone-friendly": "Drone photography permitted",
    "permit-required": "Requires an access permit",
    "guided-only": "Only accessible with a licensed guide",
    "self-guided": "Comfortably explored independently",
    "scenic-drive": "Notable scenic driving route",
    "eco-conscious": "Certified or reputed for ethical/eco practices",
    "festival-linked": "Tied to a specific festival or seasonal event",
}


async def main() -> None:
    async with async_session_maker() as session:
        existing = {t for (t,) in (await session.execute(select(TagVocab.tag))).all()}
        rows = [
            {"tag": tag, "description": desc}
            for tag, desc in TAGS.items()
            if tag not in existing
        ]
        if rows:
            stmt = insert(TagVocab).values(rows)
            stmt = stmt.on_conflict_do_nothing(index_elements=["tag"])
            await session.execute(stmt)
            await session.commit()
        print(f"tag_vocab: {len(existing)} already present, {len(rows)} added, "
              f"{len(existing) + len(rows)} total.")


if __name__ == "__main__":
    asyncio.run(main())
