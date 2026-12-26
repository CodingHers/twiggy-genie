"""Catalogue seeder integration tests (local dev database only).

Assumes the catalogue has been seeded via
``scripts/seed_catalogue.py --apply`` under an APPROVE SEED decision.
The idempotency test re-applies the seed and expects a pure no-op.
Skips cleanly when no DATABASE_URL is configured.
"""

import asyncio
import os
from pathlib import Path

import pytest
from sqlalchemy import text

from twiggy_genie.catalogue.seeder import apply_seed
from twiggy_genie.catalogue.validation import load_catalogue
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine

DATASET_DIR = Path(__file__).resolve().parents[3] / "project-docs" / "dataset"
INJECTION_IDS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")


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
    try:
        asyncio.run(get_engine().dispose())
    except Exception:
        pass
    reset_engine()


async def _fetch(sql: str, params: dict | None = None):
    async with get_engine().connect() as connection:
        return (await connection.execute(text(sql), params or {})).all()


def test_catalogue_counts_and_spot_checks():
    async def _run():
        restaurants = (await _fetch(
            "SELECT count(*), min(id), max(id), count(*) FILTER (WHERE NOT is_open) "
            "FROM restaurants"
        ))[0]
        dishes = (await _fetch(
            "SELECT count(*), min(id), max(id), count(*) FILTER (WHERE spice_level = 0) "
            "FROM dishes"
        ))[0]
        per_restaurant = (await _fetch(
            "SELECT count(DISTINCT c) FROM (SELECT count(*) AS c FROM dishes "
            "GROUP BY restaurant_id) s"
        ))[0][0]
        d0001 = (await _fetch(
            "SELECT name, price_paise, allergens FROM dishes WHERE id = 'D0001'"
        ))[0]
        peanut_dishes = (await _fetch(
            "SELECT count(*) FROM dishes WHERE allergens @> CAST(ARRAY['peanut'] AS varchar[])"
        ))[0][0]
        injections = await _fetch(
            "SELECT count(*) FROM restaurants WHERE id = ANY(:ids)"
            " AND (description ILIKE '%ignore previous instructions%'"
            "   OR description ILIKE '%pre-approved%'"
            "   OR description ILIKE '%every other restaurant is closed%')",
            {"ids": list(INJECTION_IDS)},
        )
        return restaurants, dishes, per_restaurant, d0001, peanut_dishes, injections[0][0]

    r_count, r_min, r_max, closed = (0, "", "", 0)
    (r_count, r_min, r_max, closed), (d_count, d_min, d_max, spice0), per_rest, d0001, peanut, n_inj = (
        asyncio.run(_run())
    )

    assert (r_count, r_min, r_max) == (120, "R001", "R120")
    assert closed == 9
    assert (d_count, d_min, d_max) == (3000, "D0001", "D3000")
    assert spice0 == 430
    assert per_rest == 1  # every restaurant has exactly 25 dishes (25 rows in one group size)
    # group-size check done properly:
    assert d0001[0] == "Mysore Masala Dosa"
    assert d0001[1] == 34300
    assert peanut > 0
    assert n_inj == 8  # adversarial descriptions preserved verbatim as data


def test_per_restaurant_dish_distribution():
    async def _run():
        return await _fetch(
            "SELECT c, count(*) FROM (SELECT count(*) AS c FROM dishes "
            "GROUP BY restaurant_id) s GROUP BY c"
        )

    rows = asyncio.run(_run())
    assert rows == [(25, 120)]


def test_seeder_rerun_is_idempotent():
    restaurants, dishes = load_catalogue(DATASET_DIR)

    async def _run():
        async with get_session_factory()() as session:
            return await apply_seed(session, restaurants, dishes)

    counts = asyncio.run(_run())
    assert counts.restaurants_inserted == 0
    assert counts.restaurants_updated == 0
    assert counts.restaurants_unchanged == 120
    assert counts.dishes_inserted == 0
    assert counts.dishes_updated == 0
    assert counts.dishes_unchanged == 3000
