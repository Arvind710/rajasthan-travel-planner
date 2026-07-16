import asyncio
import logging
import os

from sqlalchemy import select

from app.db.models import Attraction
from app.db.session import async_session_maker

from .core.llm import LLMEnricher

logging.basicConfig(level=logging.INFO)

async def main():
    from dotenv import load_dotenv
    load_dotenv()
    if not os.environ.get("GROQ_API_KEY"):
        logging.error("GROQ_API_KEY not set")
        return

    enricher = LLMEnricher()
    valid_tags = ["photogenic", "romantic", "luxury", "iconic", "crowded", "authentic", "adventure", "history", "spiritual"]

    async with async_session_maker() as session:
        stmt = select(Attraction).where(Attraction.description.is_not(None), Attraction.description != '').limit(3)
        res = await session.execute(stmt)
        attractions = res.scalars().all()

        for attr in attractions:
            tags = await enricher.extract_tastes(attr.description, valid_tags)
            new_desc = await enricher.rewrite_prose(attr.description)

            logging.info(f"Attr: {attr.name}")
            logging.info(f"  Old: {attr.description}")
            logging.info(f"  New: {new_desc}")
            logging.info(f"  Tags: {tags}")

if __name__ == "__main__":
    asyncio.run(main())
