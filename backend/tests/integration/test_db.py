"""PostgreSQL integration smoke test.

Skips cleanly when no DATABASE_URL is configured (env var or backend/.env).
Never prints the connection URL or any credential.
"""

import asyncio
import os
from pathlib import Path

import pytest
from sqlalchemy import text

from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import get_engine, reset_engine

EXPECTED_TABLES = {"users", "user_profiles", "restaurants", "dishes"}


def _load_database_url() -> str | None:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            if line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return None


@pytest.fixture(autouse=True)
def _database_url(monkeypatch):
    url = _load_database_url()
    if url is None:
        pytest.skip("DATABASE_URL not configured (env var or backend/.env)")
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    reset_engine()
    yield
    get_settings.cache_clear()
    # Dispose pooled connections before dropping the cached engine.
    try:
        asyncio.run(get_engine().dispose())
    except Exception:
        pass
    reset_engine()


def test_database_round_trip_and_tables():
    async def _run() -> set[str]:
        async with get_engine().connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
            rows = await connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public'"
                )
            )
            return {row[0] for row in rows}

    tables = asyncio.run(_run())
    assert EXPECTED_TABLES <= tables
