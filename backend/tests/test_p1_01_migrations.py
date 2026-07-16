import os

import pytest
from sqlalchemy import text


@pytest.mark.phase1
@pytest.mark.asyncio
async def test_p1_01_migrations(test_engine):
    """
    EV-P1-01 | migrations | int | `upgrade head` from empty; `downgrade base`; re-upgrade; loader runs → no residue differences
    """

    # We run alembic synchronously using its API, targeting the test database.
    # We must use a sync driver for alembic's programmatic API by default if env.py uses sync URL.
    # Our env.py supports async migrations via run_async_migrations if run from CLI,
    # but we can invoke it via CLI or programmatic.
    # Since env.py uses app.db.session.DATABASE_URL, we've already overridden it in conftest.py.

    # It's safer to just run the alembic CLI tool via subprocess to perfectly emulate production.
    import subprocess

    env = os.environ.copy()

    # Upgrade head
    res = subprocess.run([".venv/bin/alembic", "upgrade", "head"], cwd=os.path.dirname(__file__) + "/..", env=env, capture_output=True, text=True)
    assert res.returncode == 0, f"Upgrade head failed: {res.stderr}"

    # Downgrade base
    res = subprocess.run([".venv/bin/alembic", "downgrade", "base"], cwd=os.path.dirname(__file__) + "/..", env=env, capture_output=True, text=True)
    assert res.returncode == 0, f"Downgrade base failed: {res.stderr}"

    # Assert no user tables remain
    async with test_engine.connect() as conn:
        result = await conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public';"))
        tables = [row[0] for row in result]
        user_tables = [t for t in tables if t != 'alembic_version']
        assert len(user_tables) == 0, f"Tables left over after downgrade: {user_tables}"

    # Re-upgrade
    res = subprocess.run([".venv/bin/alembic", "upgrade", "head"], cwd=os.path.dirname(__file__) + "/..", env=env, capture_output=True, text=True)
    assert res.returncode == 0, f"Re-upgrade head failed: {res.stderr}"
