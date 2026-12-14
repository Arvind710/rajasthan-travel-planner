"""
Phase-2 section 6 acceptance check: row thresholds + query-bank pass rate
against the REAL ingested KB (not the throwaway test DB other tests use).

conftest.py overrides DATABASE_URL to point at travel_planner_test for
isolation, so this test opens its own connection straight to the .env
DATABASE_URL to check what's actually been ingested.
"""
import os

import asyncpg
import pytest
import yaml
from dotenv import dotenv_values

# conftest.py overrides os.environ["DATABASE_URL"] for test isolation, so read
# the real one straight out of the .env file rather than via load_dotenv (which
# never clobbers an already-set env var, and would otherwise silently give us
# back the test DB URL here).
_root_env = dotenv_values(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"))
if not _root_env.get("DATABASE_URL"):
    pytest.skip(
        "needs the real knowledge-base DATABASE_URL in the repo-root .env (not available in CI)",
        allow_module_level=True,
    )
REAL_DATABASE_URL = _root_env["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
REAL_DATABASE_URL_ASYNC = REAL_DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")

THRESHOLDS = {
    "attractions": 120,
    "stays": 150,
    "restaurants": 80,
    "experiences": 40,
    "viewpoints": 25,
    "events": 20,
    "stories": 40,
    "scam_patterns": 10,
}
CITY_THRESHOLD = 8


@pytest.mark.asyncio
async def test_ev_p2_16_row_thresholds():
    conn = await asyncpg.connect(REAL_DATABASE_URL)
    try:
        city_count = await conn.fetchval("SELECT count(*) FROM cities")
        assert city_count >= CITY_THRESHOLD, f"Expected >={CITY_THRESHOLD} cities, got {city_count}"

        shortfalls = []
        for table, minimum in THRESHOLDS.items():
            count = await conn.fetchval(f"SELECT count(*) FROM {table}")
            if count < minimum:
                shortfalls.append(f"{table}: {count} < {minimum}")
        assert not shortfalls, "Row-threshold shortfalls: " + "; ".join(shortfalls)

        # road_matrix must cover every directed pair among seed cities
        city_ids = [r["id"] for r in await conn.fetch("SELECT id FROM cities")]
        expected_pairs = len(city_ids) * (len(city_ids) - 1)
        pair_count = await conn.fetchval(
            "SELECT count(distinct origin_city_id || '-' || destination_city_id) FROM road_matrix"
        )
        assert pair_count >= expected_pairs, (
            f"road_matrix missing pairs: has {pair_count}, need {expected_pairs} "
            f"for {len(city_ids)} cities"
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_ev_p2_16_query_bank():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.dal.discover import query as dal_query

    engine = create_async_engine(REAL_DATABASE_URL_ASYNC, echo=False)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)

    yaml_path = os.path.join(os.path.dirname(__file__), "..", "evals", "query_bank.yaml")
    with open(yaml_path) as f:
        queries = yaml.safe_load(f)["queries"]

    passed = 0
    failed = []
    async with session_maker() as session:
        for q in queries:
            results = await dal_query(session, text_query=q["text"])
            if len(results) >= q["expected_entities_min"]:
                passed += 1
            else:
                failed.append((q["text"], len(results), q["expected_entities_min"]))
    await engine.dispose()

    total = len(queries)
    assert passed / total >= 36 / 40, (
        f"Query bank v0: {passed}/{total} passed (need >=36/40). "
        f"Failures: {failed}"
    )
