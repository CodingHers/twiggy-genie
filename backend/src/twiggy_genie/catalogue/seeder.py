"""Idempotent catalogue seeder (restaurants + dishes).

Seeding is always explicit -- never on app startup. ``apply_seed``
upserts by original source ID in a single transaction and reports
inserted/updated/unchanged counts; re-running it on an unchanged
catalogue is a no-op. Descriptions (including adversarial ones) are
stored verbatim as untrusted display data.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.catalogue.validation import rupees_to_paise, validate_catalogue
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.models.restaurant import Restaurant

_RESTAURANT_FIELDS = (
    "id", "name", "city", "cuisine", "description", "lat", "lng",
    "rating", "open_hours", "is_open", "price_band",
)
_DISH_FIELDS = (
    "id", "restaurant_id", "name", "veg_type", "jain_friendly",
    "spice_level", "allergens", "price_paise", "prep_minutes", "rating",
)


@dataclass
class SeedCounts:
    restaurants_inserted: int = 0
    restaurants_updated: int = 0
    restaurants_unchanged: int = 0
    dishes_inserted: int = 0
    dishes_updated: int = 0
    dishes_unchanged: int = 0


def _decimal_rating(value):
    # DB Numeric columns come back as Decimal; normalise incoming ratings
    # the same way so idempotency diffs compare equal (Decimal != float).
    return None if value is None else Decimal(str(value))


def restaurant_row(record: dict) -> dict:
    row = {field: record[field] for field in _RESTAURANT_FIELDS}
    row["rating"] = _decimal_rating(row["rating"])
    return row


def dish_row(record: dict) -> dict:
    row = {field: record[field] for field in _DISH_FIELDS if field != "price_paise"}
    row["price_paise"] = rupees_to_paise(record["price"])
    row["rating"] = _decimal_rating(row["rating"])
    row["allergens"] = list(record["allergens"])
    return row


def plan_upserts(existing: dict[str, dict], incoming: dict[str, dict]):
    """Pure diff: returns (to_insert, to_update, unchanged_count)."""
    to_insert = {k: v for k, v in incoming.items() if k not in existing}
    to_update = {
        k: v for k, v in incoming.items()
        if k in existing and existing[k] != v
    }
    unchanged = sum(1 for k, v in incoming.items() if k in existing and existing[k] == v)
    return to_insert, to_update, unchanged


async def load_existing(session: AsyncSession) -> tuple[dict[str, dict], dict[str, dict]]:
    restaurants = {
        r.id: {f: getattr(r, f) for f in _RESTAURANT_FIELDS}
        for r in (await session.execute(select(Restaurant))).scalars()
    }
    dishes = {
        d.id: {f: (list(getattr(d, f)) if f == "allergens" else getattr(d, f))
               for f in _DISH_FIELDS}
        for d in (await session.execute(select(Dish))).scalars()
    }
    return restaurants, dishes


async def apply_seed(
    session: AsyncSession, restaurants: list[dict], dishes: list[dict]
) -> SeedCounts:
    """Validate, then upsert the catalogue in one transaction.

    Raises ValueError (without writing anything) if validation fails.
    """
    result = validate_catalogue(restaurants, dishes)
    if not result.ok:
        preview = "; ".join(result.errors[:10])
        raise ValueError(
            f"catalogue validation failed with {len(result.errors)} error(s): {preview}"
        )

    incoming_restaurants = {r["id"]: restaurant_row(r) for r in restaurants}
    incoming_dishes = {d["id"]: dish_row(d) for d in dishes}

    existing_restaurants, existing_dishes = await load_existing(session)
    r_insert, r_update, r_same = plan_upserts(existing_restaurants, incoming_restaurants)
    d_insert, d_update, d_same = plan_upserts(existing_dishes, incoming_dishes)

    for row in r_insert.values():
        session.add(Restaurant(**row))
    for row in d_insert.values():
        session.add(Dish(**row))
    # flush inserts first so dish FK targets exist, then apply updates
    await session.flush()
    for rid, row in r_update.items():
        obj = await session.get(Restaurant, rid)
        for key, value in row.items():
            if key != "id":
                setattr(obj, key, value)
    for did, row in d_update.items():
        obj = await session.get(Dish, did)
        for key, value in row.items():
            if key != "id":
                setattr(obj, key, value)

    await session.commit()
    return SeedCounts(
        restaurants_inserted=len(r_insert),
        restaurants_updated=len(r_update),
        restaurants_unchanged=r_same,
        dishes_inserted=len(d_insert),
        dishes_updated=len(d_update),
        dishes_unchanged=d_same,
    )
