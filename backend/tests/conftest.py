import asyncio
import os
import sys
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtures.mock_http import MockHttpRouter  # noqa: E402

# Set testing DB URL
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test")
os.environ["DATABASE_URL"] = TEST_DB_URL  # Override for app settings
os.environ["LLM_MODE"] = "replay"
# Phase 8 §4.5 (EC-I-11): traveller_profiles encryption has no plaintext
# fallback -- a fixed, test-only Fernet key so the suite can exercise the
# real encrypt/decrypt path without a real secret ever living in the repo.
os.environ.setdefault("PII_ENCRYPTION_KEY", "7NJX_iQ5TuTFtWBTAKJBzUW-aTCvVAQRd8x7Hgk71tc=")
os.environ.setdefault("GUEST_COOKIE_SECRET", "test-only-guest-cookie-secret")
os.environ.setdefault("ADMIN_BASIC_PASSWORD", "test-only-admin-password")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-only-supabase-jwt-secret-32-bytes-min")

@pytest_asyncio.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test case."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

_DB_SETUP_DONE = False

@pytest_asyncio.fixture(scope="function")
async def test_engine():
    global _DB_SETUP_DONE
    if not _DB_SETUP_DONE:
        # Setup: drop and create the test database
        sys_url = TEST_DB_URL.replace("travel_planner_test", "postgres")

        conn = await asyncpg.connect(sys_url.replace("+asyncpg", ""))
        await conn.execute("DROP DATABASE IF EXISTS travel_planner_test (FORCE);")
        await conn.execute("CREATE DATABASE travel_planner_test;")
        await conn.close()

        conn_test = await asyncpg.connect(TEST_DB_URL.replace("+asyncpg", ""))
        await conn_test.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        await conn_test.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")
        await conn_test.close()

        # Run alembic upgrade head to create the schema in the test database
        import subprocess
        env = os.environ.copy()
        env["DATABASE_URL"] = TEST_DB_URL
        subprocess.run([".venv/bin/alembic", "upgrade", "head"], cwd=os.path.dirname(__file__) + "/..", env=env, check=True)

        _DB_SETUP_DONE = True

    engine = create_async_engine(TEST_DB_URL, echo=False)

    yield engine

    await engine.dispose()

@pytest_asyncio.fixture(scope="function")
def async_session_maker(test_engine):
    return async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

@pytest_asyncio.fixture
async def db_session(test_engine, async_session_maker) -> AsyncGenerator[AsyncSession, None]:
    # Tests (and the code they exercise, e.g. Loader.load) may call
    # session.commit() directly, which ends the outer transaction and
    # defeats a begin_nested()/rollback isolation strategy. So instead
    # we truncate everything before each test for a guaranteed-clean slate.
    async with test_engine.begin() as conn:
        tables = (await conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename != 'alembic_version'"
        ))).scalars().all()
        if tables:
            await conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))

    async with async_session_maker() as session:
        yield session
        await session.rollback()

@pytest_asyncio.fixture
async def golden_kb(db_session: AsyncSession):
    """Phase 4 §4.8: the shared synthetic golden-trip KB (5 cities, ~25
    attractions, deliberately covering closed-days/heat/crowd/mobility/
    golden-hour/fort-diversity cases) -- see evals/golden_trips/kb_fixture.py
    for the exact rows and why each exists."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from evals.golden_trips.kb_fixture import seed_golden_kb

    await seed_golden_kb(db_session)
    # Real agents (Phase 4) query the KB through fresh sessions opened via
    # EngineContext.session_factory -- those only see committed data, unlike
    # a plain flush() within this fixture's own session/transaction.
    await db_session.commit()
    return db_session


@pytest_asyncio.fixture
async def kb_snapshot(db_session: AsyncSession):
    from app.db.models import Attraction, City, Stay

    udaipur = City(
        id="city-udaipur",
        name="Udaipur",
        slug="udaipur",
        geo_lat=24.5854,
        geo_lon=73.7125,
        source_url="http://mock",
        fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
    )
    kumbhalgarh = City(
        id="city-kumbhalgarh",
        name="Kumbhalgarh",
        slug="kumbhalgarh",
        geo_lat=25.1493,
        geo_lon=73.5822,
        source_url="http://mock",
        fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
    )

    city_palace = Attraction(
        id="attr-city-palace",
        name="City Palace",
        slug="city-palace-udaipur",
        city_id="city-udaipur",
        geo_lat=24.576,
        geo_lon=73.683,
        kind="monument",
        kind_data={"open_on": ["tue", "wed", "thu", "fri", "sat", "sun"]},
        source_url="http://mock",
        fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
        embedding=[0.0] * 384,
    )

    defunct_stay = Stay(
        id="stay-defunct",
        name="Old Haveli",
        slug="old-haveli",
        city_id="city-udaipur",
        source_url="http://mock",
        fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
        tier="defunct"
    )

    romantic_palace = Stay(
        id="stay-romantic",
        name="Taj Lake Palace",
        slug="taj-lake-palace",
        city_id="city-udaipur",
        source_url="http://mock",
        fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
        price_band="over-budget",
        embedding=[1.0] + [0.0] * 383,
    )

    db_session.add_all([udaipur, kumbhalgarh, city_palace, defunct_stay, romantic_palace])
    await db_session.flush()

    return db_session


@pytest.fixture
def mock_http() -> MockHttpRouter:
    """Phase 5 §4.8 (evals.md §0.3's standard `mock_http` fixture): a
    per-test URL router for the Verification Agent, backed by
    `httpx.MockTransport` -- see tests/fixtures/mock_http.py for why that's
    equivalent to (and safer than) a literal local server for this purpose."""
    return MockHttpRouter()
