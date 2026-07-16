import asyncio
import os

import yaml
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '.env'))
os.environ['DATABASE_URL'] = os.environ.get('DATABASE_URL', '').replace('postgresql://', 'postgresql+asyncpg://')

# noqa: E402 below - these must follow load_dotenv()/env rewrite above
from app.dal.discover import query  # noqa: E402
from app.db.session import async_session_maker  # noqa: E402


async def run_evals():
    yaml_path = os.path.join(os.path.dirname(__file__), 'query_bank.yaml')
    with open(yaml_path, 'r') as f:
        data = yaml.safe_load(f)

    queries = data.get("queries", [])

    passed = 0
    failed = []

    print(f"Starting Query Bank Evaluation (v0) - {len(queries)} queries")
    print("-" * 50)

    async with async_session_maker() as session:
        for q in queries:
            text = q['text']
            min_ent = q['expected_entities_min']

            # Use discover.query to fan out and get results
            results = await query(session, text_query=text)

            if len(results) >= min_ent:
                passed += 1
                # print(f"✅ {text} (Found: {len(results)})")
            else:
                failed.append((text, len(results), min_ent))
                print(f"❌ {text} (Found: {len(results)}, Expected: {min_ent})")

    print("-" * 50)
    print(f"Evaluation Complete: {passed}/{len(queries)} Passed ({(passed/len(queries))*100:.1f}%)")

    if failed:
        print("\nFailed Queries:")
        for t, f_count, e_count in failed:
            print(f" - '{t}': got {f_count}, wanted {e_count}")

if __name__ == "__main__":
    asyncio.run(run_evals())
