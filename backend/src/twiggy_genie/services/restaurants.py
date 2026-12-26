"""Restaurant search (DEC-009: open restaurants only)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.domain.exceptions import NotFoundError


async def search_restaurants(
    session: AsyncSession,
    ctx: UserContext,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    price_band: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[Restaurant]:
    """All matching restaurants, open first (DEC-012).

    Closed restaurants are discoverable with ``is_open`` exposed, but
    remain unorderable -- add/preview/placement recheck availability.
    """
    stmt = select(Restaurant)
    if city is not None:
        stmt = stmt.where(Restaurant.city == city)
    if cuisine is not None:
        stmt = stmt.where(Restaurant.cuisine == cuisine)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)
    stmt = stmt.order_by(
        Restaurant.is_open.desc(),
        Restaurant.rating.desc().nulls_last(),
        Restaurant.id.asc(),
    )
    stmt = stmt.limit(max(1, min(limit, 50))).offset(max(0, offset))
    return list((await session.execute(stmt)).scalars().all())


async def get_restaurant(session: AsyncSession, restaurant_id: str) -> Restaurant:
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise NotFoundError(f"restaurant {restaurant_id!r} not found")
    return restaurant
