import asyncio

import asyncpg


async def check_db():
    conn = await asyncpg.connect('postgresql://postgres:postgres@localhost:5432/planner')
    tables = await conn.fetch("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    print("Tables:")
    for t in tables:
        print("-", t['table_name'])

    print("\nRow counts:")
    for t in tables:
        table_name = t['table_name']
        count = await conn.fetchval(f"SELECT count(*) FROM {table_name}")
        print(f"{table_name}: {count}")
    await conn.close()

if __name__ == '__main__':
    asyncio.run(check_db())
