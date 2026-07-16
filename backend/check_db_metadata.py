import asyncio

import asyncpg


async def check_db():
    conn = await asyncpg.connect('postgresql://postgres:postgres@localhost:5432/planner')
    tables = [
        'cities', 'attractions', 'stays', 'restaurants', 'experiences', 'viewpoints', 'events', 'stories', 'scam_patterns'
    ]
    print("Checking source_url, fetched_at, and embedding...\n")
    for t in tables:
        # Check if table has source_url and fetched_at and embedding
        cols = await conn.fetch(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{t}'")
        col_names = [c['column_name'] for c in cols]

        has_source = 'source_url' in col_names
        has_fetched = 'fetched_at' in col_names
        has_embedding = 'embedding' in col_names

        if not has_source and not has_fetched and not has_embedding:
            # Check if there is an inheritance or node table?
            # Actually just count
            pass

        print(f"Table: {t}")
        try:
            total = await conn.fetchval(f"SELECT count(*) FROM {t}")

            if 'source_url' in col_names and 'fetched_at' in col_names:
                missing_source = await conn.fetchval(f"SELECT count(*) FROM {t} WHERE source_url IS NULL OR fetched_at IS NULL")
                print(f"  Missing source_url or fetched_at: {missing_source}/{total}")
            else:
                print("  Columns source_url or fetched_at missing in table schema.")

            if 'embedding' in col_names:
                missing_embedding = await conn.fetchval(f"SELECT count(*) FROM {t} WHERE embedding IS NULL")
                print(f"  Missing embedding: {missing_embedding}/{total}")
            else:
                print("  Column embedding missing in table schema.")
        except Exception as e:
            print(f"  Error: {e}")

    await conn.close()

if __name__ == '__main__':
    asyncio.run(check_db())
