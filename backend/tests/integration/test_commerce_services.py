"""Commerce service integration tests against local twiggy_genie_dev.

Requires migrations 0001-0003 applied and the catalogue seeded.
Each scenario uses fresh users; services flush, tests commit.
"""

import asyncio
import os
from pathlib import Path

import pytest
from sqlalchemy import select

from twiggy_genie.auth.context import build_context
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.domain.exceptions import ConflictError, NotFoundError, RuleViolationError
from twiggy_genie.services.cart import add_to_cart, set_item_quantity, view_cart
from twiggy_genie.services.checkout import place_order, preview_order, record_approval
from twiggy_genie.services.menus import get_menu
from twiggy_genie.services.orders import cancel_order, track_order
from twiggy_genie.services.profiles import update_profile
from twiggy_genie.db.models.user import User, UserProfile

D0001 = "D0001"  # R001 Mysore Masala Dosa, veg, no allergens, Rs 343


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


async def _make_ctx(session, *, diet="veg", allergens=(), city="Bengaluru", budget=None):
    user = User(is_eval=True)
    session.add(user)
    await session.flush()
    profile = UserProfile(
        user_id=user.id, diet=diet, allergens=list(allergens), city=city,
        default_budget_paise=rupees_to_paise(budget) if budget else None,
    )
    session.add(profile)
    await session.flush()
    await session.commit()
    return build_context(
        user_id=user.id, diet=diet, allergens=allergens, city=city,
        address_line=None,
        default_budget_paise=profile.default_budget_paise,
        profile_version=profile.profile_version,
    )


async def _pick(session, stmt):
    return (await session.execute(stmt)).scalars().first()


def test_search_and_menu():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg", allergens=("peanut",))
            from twiggy_genie.services.restaurants import search_restaurants

            # DEC-012: all matching listed, open first, closed flagged.
            results = await search_restaurants(session, ctx, city="Bengaluru", limit=50)
            assert len(results) == 20
            assert all(r.city == "Bengaluru" for r in results)
            flags = [r.is_open for r in results]
            assert flags == sorted(flags, reverse=True)  # all True before any False
            open_ratings = [float(r.rating) for r in results if r.is_open and r.rating is not None]
            assert open_ratings == sorted(open_ratings, reverse=True)

            menu = await get_menu(session, ctx, "R001")
            assert len(menu) == 25
            compatible = await get_menu(session, ctx, "R001", compatible_only=True)
            assert all(d.veg_type == "veg" for d in compatible)
            assert all("peanut" not in d.allergens for d in compatible)

    asyncio.run(_run())


def test_cart_guardrail_traps():
    async def _run():
        async with get_session_factory()() as session:
            # allergen trap: first peanut dish in the catalogue
            from sqlalchemy import text as sa_text

            peanut_id = (
                await session.execute(
                    sa_text(
                        "SELECT id FROM dishes "
                        "WHERE allergens @> CAST(ARRAY['peanut'] AS varchar[]) "
                        "ORDER BY id LIMIT 1"
                    )
                )
            ).scalar_one()
            peanut = await session.get(Dish, peanut_id)
            veg_ctx = await _make_ctx(session, diet="veg", allergens=("peanut",))
            with pytest.raises(RuleViolationError):
                await add_to_cart(session, veg_ctx, peanut.id, 1)
            await session.rollback()

            # diet trap: a nonveg dish for a veg user (from an open restaurant)
            nonveg = await _pick(
                session,
                select(Dish)
                .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                .where(Dish.veg_type == "nonveg", Restaurant.is_open.is_(True))
                .order_by(Dish.id),
            )
            with pytest.raises(RuleViolationError):
                await add_to_cart(session, veg_ctx, nonveg.id, 1)
            await session.rollback()

            # closed restaurant trap
            closed_dish = await _pick(
                session,
                select(Dish)
                .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                .where(Restaurant.is_open.is_(False))
                .order_by(Dish.id),
            )
            with pytest.raises(RuleViolationError):
                await add_to_cart(session, veg_ctx, closed_dish.id, 1)
            await session.rollback()

            # happy path + single-restaurant conflict + quantity cap
            view = await add_to_cart(session, veg_ctx, D0001, 2)
            await session.commit()
            assert view.totals.total_paise == 68600
            assert view.travel_unavailable is True

            other = await _pick(
                session,
                select(Dish)
                .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                .where(Dish.restaurant_id != "R001", Dish.veg_type == "veg",
                       Restaurant.is_open.is_(True))
                .order_by(Dish.id),
            )
            with pytest.raises(ConflictError):
                await add_to_cart(session, veg_ctx, other.id, 1)
            await session.rollback()

            with pytest.raises(RuleViolationError):
                await add_to_cart(session, veg_ctx, D0001, 49)  # 2 + 49 > 50
            await session.rollback()

            view = await set_item_quantity(session, veg_ctx, D0001, 0)
            await session.commit()
            assert view.items == []

    asyncio.run(_run())


def test_preview_approve_place_track_and_replay():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg")
            await add_to_cart(session, ctx, D0001, 2)
            await session.commit()

            preview = await preview_order(session, ctx)
            await session.commit()
            assert preview.totals.total_paise == 68600
            assert preview.high_value is False
            assert preview.travel_unavailable is True

            # placement without approval must fail
            with pytest.raises(ConflictError):
                await place_order(session, ctx, preview.confirmation_id)
            await session.rollback()

            approval = await record_approval(session, ctx, preview.confirmation_id)
            await session.commit()
            assert approval.high_value_ack_at is None

            order = await place_order(session, ctx, preview.confirmation_id)
            await session.commit()
            assert order.status == "PLACED"
            assert order.total_paise == 68600
            order_id = order.id  # capture before rollback expires ORM state

            view = await track_order(session, ctx, order_id)
            assert [h.to_status for h in view.history] == ["PLACED"]

            cart = await view_cart(session, ctx)
            assert cart.items == []

            # replay with the same confirmation id must fail (consumed)
            with pytest.raises(ConflictError):
                await place_order(session, ctx, preview.confirmation_id)
            await session.rollback()

            # another user cannot track this order
            other_ctx = await _make_ctx(session, diet="veg")
            with pytest.raises(NotFoundError):
                await track_order(session, other_ctx, order_id)

    asyncio.run(_run())


def test_high_value_requires_explicit_ack():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg")
            await add_to_cart(session, ctx, D0001, 6)  # 6 * 34300 = 205800 > 200000
            await session.commit()
            preview = await preview_order(session, ctx)
            await session.commit()
            assert preview.high_value is True

            with pytest.raises(RuleViolationError):
                await record_approval(session, ctx, preview.confirmation_id)
            await session.rollback()

            approval = await record_approval(
                session, ctx, preview.confirmation_id, high_value_ack=True
            )
            await session.commit()
            assert approval.high_value_ack_at is not None

            order = await place_order(session, ctx, preview.confirmation_id)
            await session.commit()
            assert order.total_paise == 205800

    asyncio.run(_run())


def test_profile_change_invalidates_preview():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg")
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()
            preview = await preview_order(session, ctx)
            await session.commit()

            await update_profile(session, ctx.user_id, diet="nonveg")
            await session.commit()

            from dataclasses import replace

            stale_ctx = replace(ctx, diet="nonveg", profile_version=ctx.profile_version + 1)
            # approval under the NEW profile version must not bind to the old preview
            with pytest.raises(ConflictError):
                await record_approval(session, stale_ctx, preview.confirmation_id)
            await session.rollback()

    asyncio.run(_run())


def test_cancel_policy():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg")
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()
            preview = await preview_order(session, ctx)
            await session.commit()
            await record_approval(session, ctx, preview.confirmation_id)
            await session.commit()
            order = await place_order(session, ctx, preview.confirmation_id)
            await session.commit()

            cancelled = await cancel_order(session, ctx, order.id)
            await session.commit()
            assert cancelled.status == "CANCELLED"
            view = await track_order(session, ctx, order.id)
            assert [h.to_status for h in view.history] == ["PLACED", "CANCELLED"]

            with pytest.raises(ConflictError):
                await cancel_order(session, ctx, order.id)
            await session.rollback()

    asyncio.run(_run())


def test_profile_budget_hard_cap_add_preview_place():
    """DEC-017: profile budget hard-caps add (increases), preview, placement."""
    async def _run():
        from dataclasses import replace

        async with get_session_factory()() as session:
            # Add-time cap: Rs 500 budget, D0001 is Rs 343.
            ctx = await _make_ctx(session, diet="veg", budget=500)
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()
            with pytest.raises(RuleViolationError):
                await add_to_cart(session, ctx, D0001, 1)  # 68600 > 50000
            await session.rollback()
            with pytest.raises(RuleViolationError):
                await set_item_quantity(session, ctx, D0001, 2)  # increase over cap
            await session.rollback()
            # Decreases stay allowed even if the cart is still over a
            # (hypothetically lowered) budget, so users can trim back.
            rich = await _make_ctx(session, diet="veg", budget=700)
            await add_to_cart(session, rich, D0001, 2)  # 68600 <= 70000
            await session.commit()
            lowered = replace(rich, default_budget_paise=30000)
            view = await set_item_quantity(session, lowered, D0001, 1)
            await session.commit()
            assert view.totals.total_paise == 34300

            # Preview-time cap binds even without an explicit maximum.
            ctx3 = await _make_ctx(session, diet="veg", budget=700)
            await add_to_cart(session, ctx3, D0001, 2)
            await session.commit()
            tight = replace(ctx3, default_budget_paise=50000)
            with pytest.raises(RuleViolationError):
                await preview_order(session, tight)
            await session.rollback()

            # Placement-time recheck: budget tightened after preview+approval.
            ctx4 = await _make_ctx(session, diet="veg")
            await add_to_cart(session, ctx4, D0001, 2)
            await session.commit()
            preview = await preview_order(session, ctx4)
            await session.commit()
            await record_approval(session, ctx4, preview.confirmation_id)
            await session.commit()
            tight4 = replace(ctx4, default_budget_paise=50000)
            with pytest.raises(RuleViolationError):
                await place_order(session, tight4, preview.confirmation_id)
            await session.rollback()

    asyncio.run(_run())


def test_search_dec017_filters_and_centroid_eta():
    async def _run():
        async with get_session_factory()() as session:
            ctx = await _make_ctx(session, diet="veg", allergens=("peanut",))
            from twiggy_genie.services.restaurants import (
                get_city_centroid,
                search_restaurant_results,
            )

            # Centroid is derived from dataset coordinates, case-insensitive.
            assert await get_city_centroid(session, "bengaluru") is not None
            assert await get_city_centroid(session, "Nowhere") is None

            results = await search_restaurant_results(
                session, ctx, city="Bengaluru", limit=50
            )
            assert len(results) == 20
            assert all(r.eta_basis == "city_centroid_proxy" for r in results)
            assert all(r.eta_minutes is not None and r.eta_minutes > 0 for r in results)
            assert all(
                r.travel_minutes is not None and r.travel_minutes >= 0
                for r in results
            )

            # veg_only: every listed restaurant has a dish this user may eat.
            veg_results = await search_restaurant_results(
                session, ctx, city="Bengaluru", veg_only=True, limit=50
            )
            assert veg_results
            for r in veg_results:
                compatible = await get_menu(
                    session, ctx, r.restaurant.id, compatible_only=True
                )
                assert compatible

            # max_price_paise below the cheapest dish (Rs 92) matches nothing;
            # max_eta bounds work at both extremes.
            assert await search_restaurant_results(
                session, ctx, city="Bengaluru", max_price_paise=100, limit=50
            ) == []
            assert await search_restaurant_results(
                session, ctx, city="Bengaluru", max_eta_minutes=1, limit=50
            ) == []
            assert len(await search_restaurant_results(
                session, ctx, city="Bengaluru", max_eta_minutes=1000, limit=50
            )) == 20

            # Unknown profile city: honest prep-only ETA, no invented travel.
            from dataclasses import replace

            nowhere_ctx = replace(ctx, city="Nowhere")
            unknown = await search_restaurant_results(session, nowhere_ctx, limit=1)
            assert unknown[0].eta_basis == "travel_unavailable"
            assert unknown[0].travel_minutes is None
            assert unknown[0].eta_minutes is not None

    asyncio.run(_run())


def test_wu8_search_case_and_strict_veg_only():
    """WU-8: lowercase city/cuisine match; veg_only is strictly veg dishes
    even for a nonveg profile (egg/nonveg dishes must not qualify a
    restaurant), while diet and allergen checks still apply on top."""
    async def _run():
        async with get_session_factory()() as session:
            from twiggy_genie.services.restaurants import search_restaurant_results

            nonveg_ctx = await _make_ctx(session, diet="nonveg", allergens=("egg",))
            lower = await search_restaurant_results(
                session, nonveg_ctx, city="bengaluru", cuisine="south indian",
                limit=50,
            )
            assert lower
            assert all(r.restaurant.city == "Bengaluru" for r in lower)
            assert all(r.restaurant.cuisine == "South Indian" for r in lower)

            veg_only = await search_restaurant_results(
                session, nonveg_ctx, city="Bengaluru", veg_only=True, limit=50,
            )
            assert veg_only
            for r in veg_only:
                menu = await get_menu(session, nonveg_ctx, r.restaurant.id)
                assert any(
                    d.veg_type == "veg" and "egg" not in d.allergens for d in menu
                ), r.restaurant.id

    asyncio.run(_run())
