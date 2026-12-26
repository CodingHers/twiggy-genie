"""Seed the catalogue into the configured database (explicit only).

Usage (from backend/):
    uv run python scripts/seed_catalogue.py [--dataset-dir PATH] --dry-run
    uv run python scripts/seed_catalogue.py [--dataset-dir PATH] --apply

--dry-run (default when neither flag is given) validates and reports
insert/update/unchanged counts against the current database contents
without writing anything. --apply writes in one transaction and is
only ever run under a separate APPROVE SEED decision.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from twiggy_genie.catalogue.seeder import (
    apply_seed,
    dish_row,
    load_existing,
    plan_upserts,
    restaurant_row,
)
from twiggy_genie.catalogue.validation import load_catalogue, validate_catalogue
from twiggy_genie.db.session import get_session_factory

DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[2] / "project-docs" / "dataset"
)


async def _dry_run(restaurants: list, dishes: list) -> None:
    async with get_session_factory()() as session:
        existing_restaurants, existing_dishes = await load_existing(session)
    incoming_restaurants = {r["id"]: restaurant_row(r) for r in restaurants}
    incoming_dishes = {d["id"]: dish_row(d) for d in dishes}
    r_insert, r_update, r_same = plan_upserts(existing_restaurants, incoming_restaurants)
    d_insert, d_update, d_same = plan_upserts(existing_dishes, incoming_dishes)
    print("dry-run (no writes):")
    print(f"  restaurants: insert={len(r_insert)} update={len(r_update)} unchanged={r_same}")
    print(f"  dishes:      insert={len(d_insert)} update={len(d_update)} unchanged={d_same}")


async def _apply(restaurants: list, dishes: list) -> None:
    async with get_session_factory()() as session:
        counts = await apply_seed(session, restaurants, dishes)
    print("applied:")
    print(f"  restaurants: inserted={counts.restaurants_inserted} "
          f"updated={counts.restaurants_updated} unchanged={counts.restaurants_unchanged}")
    print(f"  dishes:      inserted={counts.dishes_inserted} "
          f"updated={counts.dishes_updated} unchanged={counts.dishes_unchanged}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true",
                       help="validate and report counts only (default)")
    group.add_argument("--apply", action="store_true",
                       help="write to the configured database (APPROVE SEED only)")
    args = parser.parse_args()

    restaurants, dishes = load_catalogue(args.dataset_dir)
    result = validate_catalogue(restaurants, dishes)
    if not result.ok:
        print(f"INVALID ({len(result.errors)} error(s)):")
        for error in result.errors[:20]:
            print(f"  - {error}")
        return 1
    print(f"valid: {result.restaurant_count} restaurants, {result.dish_count} dishes")

    if args.apply:
        asyncio.run(_apply(restaurants, dishes))
    else:
        asyncio.run(_dry_run(restaurants, dishes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
