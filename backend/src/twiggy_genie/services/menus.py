"""Menu retrieval with optional diet/allergen compatible filtering."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.domain.rules import allergen_conflict, diet_allows
from twiggy_genie.services.restaurants import get_restaurant


async def get_menu(
    session: AsyncSession,
    ctx: UserContext,
    restaurant_id: str,
    *,
    compatible_only: bool = False,
) -> list[Dish]:
    """All dishes for a restaurant (id order), optionally hard-filtered
    to those compatible with the caller's diet and allergens."""
    await get_restaurant(session, restaurant_id)
    stmt = (
        select(Dish)
        .where(Dish.restaurant_id == restaurant_id)
        .order_by(Dish.id.asc())
    )
    dishes = list((await session.execute(stmt)).scalars().all())
    if compatible_only:
        dishes = [
            d
            for d in dishes
            if diet_allows(ctx.diet, d.veg_type, d.jain_friendly)
            and not allergen_conflict(ctx.allergens, d.allergens)
        ]
    return dishes
