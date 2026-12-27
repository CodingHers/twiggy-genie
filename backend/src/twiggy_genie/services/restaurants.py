"""Restaurant search (DEC-012: all matching, open first).

DEC-017 additions: optional profile-aware filters (``veg_only``,
``max_price_paise`` — a restaurant qualifies when it has at least one dish
the caller may actually eat, i.e. diet-compatible, allergen-free, and under
the price cap) and ``max_eta_minutes`` filtering, plus per-restaurant ETA
results computed from the median dish prep time plus travel time from the
trusted/proxy user point (see ``get_city_centroid``).
"""

import statistics
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.domain.exceptions import NotFoundError
from twiggy_genie.domain.rules import allergen_conflict, diet_allows, estimate_eta


@dataclass(frozen=True)
class RestaurantResult:
    restaurant: Restaurant
    eta_minutes: int | None
    travel_minutes: int | None
    eta_basis: str


async def get_city_centroid(
    session: AsyncSession, city: str | None
) -> tuple[float, float] | None:
    """Median lat/lng of a city's restaurants in the supplied dataset.

    DEC-017 travel proxy: derived only from dataset coordinates, matched
    case-insensitively; ``None`` for unknown/empty cities.
    """
    if not city:
        return None
    rows = (
        await session.execute(
            select(Restaurant.lat, Restaurant.lng).where(
                func.lower(Restaurant.city) == city.strip().lower(),
                Restaurant.lat.is_not(None),
                Restaurant.lng.is_not(None),
            )
        )
    ).all()
    if not rows:
        return None
    return (
        float(statistics.median(row.lat for row in rows)),
        float(statistics.median(row.lng for row in rows)),
    )


async def _resolve_user_point(
    session: AsyncSession, ctx: UserContext
) -> tuple[float | None, float | None, str]:
    if ctx.user_lat is not None and ctx.user_lng is not None:
        return ctx.user_lat, ctx.user_lng, ctx.eta_basis or "user_coordinates"
    centroid = await get_city_centroid(session, ctx.city)
    if centroid is not None:
        return centroid[0], centroid[1], "city_centroid_proxy"
    return None, None, "travel_unavailable"


async def _search(
    session: AsyncSession,
    ctx: UserContext,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    price_band: int | None = None,
    veg_only: bool = False,
    max_price_paise: int | None = None,
    max_eta_minutes: int | None = None,
    limit: int = 20,
    offset: int = 0,
    with_eta: bool = False,
) -> list[RestaurantResult]:
    stmt = select(Restaurant)
    if city is not None:
        # WU-8: case-insensitive exact match ("bengaluru" == "Bengaluru").
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine is not None:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)
    stmt = stmt.order_by(
        Restaurant.is_open.desc(),
        Restaurant.rating.desc().nulls_last(),
        Restaurant.id.asc(),
    )
    limit = max(1, min(limit, 200))  # WU-8: allow full-catalogue results (120)
    offset = max(0, offset)

    filtered = veg_only or max_price_paise is not None or max_eta_minutes is not None
    if not filtered and not with_eta:
        stmt = stmt.limit(limit).offset(offset)
        rows = list((await session.execute(stmt)).scalars().all())
        return [
            RestaurantResult(restaurant=r, eta_minutes=None,
                             travel_minutes=None, eta_basis="travel_unavailable")
            for r in rows
        ]

    restaurants = list((await session.execute(stmt)).scalars().all())
    dishes_by_restaurant: dict[str, list[Dish]] = {}
    if restaurants:
        dish_rows = (
            await session.execute(
                select(Dish).where(
                    Dish.restaurant_id.in_([r.id for r in restaurants])
                )
            )
        ).scalars().all()
        for dish in dish_rows:
            dishes_by_restaurant.setdefault(dish.restaurant_id, []).append(dish)

    user_lat, user_lng, basis = await _resolve_user_point(session, ctx)
    results: list[RestaurantResult] = []
    for restaurant in restaurants:
        dishes = dishes_by_restaurant.get(restaurant.id, [])
        if veg_only or max_price_paise is not None:
            qualifies = any(
                diet_allows(ctx.diet, d.veg_type, d.jain_friendly)
                # WU-8: veg_only means strictly veg dishes, even for a
                # nonveg profile whose diet check would allow egg/meat.
                and (not veg_only or d.veg_type == "veg")
                and not allergen_conflict(ctx.allergens, d.allergens)
                and (max_price_paise is None or d.price_paise <= max_price_paise)
                for d in dishes
            )
            if not qualifies:
                continue
        eta_minutes: int | None = None
        travel_minutes: int | None = None
        eta_basis = "travel_unavailable"
        if with_eta or max_eta_minutes is not None:
            if dishes:
                prep = int(statistics.median(d.prep_minutes for d in dishes))
                eta = estimate_eta(
                    prep, restaurant.lat, restaurant.lng,
                    user_lat, user_lng, basis=basis,
                )
                eta_minutes = eta.eta_minutes
                travel_minutes = eta.travel_minutes
                eta_basis = eta.basis
            if max_eta_minutes is not None and (
                eta_minutes is None or eta_minutes > max_eta_minutes
            ):
                continue
        results.append(
            RestaurantResult(
                restaurant=restaurant,
                eta_minutes=eta_minutes,
                travel_minutes=travel_minutes,
                eta_basis=eta_basis,
            )
        )
    return results[offset:offset + limit]


async def search_restaurants(
    session: AsyncSession,
    ctx: UserContext,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    price_band: int | None = None,
    veg_only: bool = False,
    max_price_paise: int | None = None,
    max_eta_minutes: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[Restaurant]:
    """All matching restaurants, open first (DEC-012), DEC-017 filters."""
    results = await _search(
        session, ctx, city=city, cuisine=cuisine, min_rating=min_rating,
        price_band=price_band, veg_only=veg_only,
        max_price_paise=max_price_paise, max_eta_minutes=max_eta_minutes,
        limit=limit, offset=offset,
        with_eta=max_eta_minutes is not None,
    )
    return [r.restaurant for r in results]


async def search_restaurant_results(
    session: AsyncSession,
    ctx: UserContext,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    price_band: int | None = None,
    veg_only: bool = False,
    max_price_paise: int | None = None,
    max_eta_minutes: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[RestaurantResult]:
    """Like ``search_restaurants`` but with per-restaurant ETA (DEC-017)."""
    return await _search(
        session, ctx, city=city, cuisine=cuisine, min_rating=min_rating,
        price_band=price_band, veg_only=veg_only,
        max_price_paise=max_price_paise, max_eta_minutes=max_eta_minutes,
        limit=limit, offset=offset, with_eta=True,
    )


async def get_restaurant(session: AsyncSession, restaurant_id: str) -> Restaurant:
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise NotFoundError(f"restaurant {restaurant_id!r} not found")
    return restaurant
