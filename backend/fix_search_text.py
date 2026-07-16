import asyncio

from sqlalchemy import text

from app.db.models import Base
from app.db.session import async_session_maker


async def fix():
    async with async_session_maker() as session:
        for table in Base.metadata.sorted_tables:
            if "search_text" in table.columns and "name" in table.columns:
                print(f"Fixing search_text for {table.name}...")
                if "description" in table.columns:
                    stmt = text(f"UPDATE {table.name} SET search_text = COALESCE(name, '') || ' ' || COALESCE(description, '') WHERE search_text IS NULL")
                else:
                    stmt = text(f"UPDATE {table.name} SET search_text = COALESCE(name, '') WHERE search_text IS NULL")
                await session.execute(stmt)
        await session.commit()
        print("Done")

if __name__ == "__main__":
    asyncio.run(fix())
