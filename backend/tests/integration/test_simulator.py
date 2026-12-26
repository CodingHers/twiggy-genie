"""Simulator integration tests: one step per tick, idempotent,
concurrent-safe, cancelled/terminal orders never advance.
Requires migrations up to 0003 and the seeded catalogue.
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, update

from twiggy_genie.auth.context import build_context
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.order import Order, OrderStatusHistory
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.services.cart import add_to_cart
from twiggy_genie.services.checkout import place_order, preview_order, record_approval
from twiggy_genie.services.orders import cancel_order
from twiggy_genie.simulator.worker import run_once

D0001 = "D0001"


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


async def _make_ctx(session, diet="veg"):
    user = User(is_eval=True)
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, diet=diet, allergens=[], city="Bengaluru"))
    await session.flush()
    await session.commit()
    return build_context(
        user_id=user.id, diet=diet, allergens=(), city="Bengaluru",
        address_line=None, default_budget_paise=None, profile_version=1,
    )


async def _park_all_orders(session_factory):
    """Make only orders backdated by this test due (shared dev DB)."""
    async with session_factory() as session:
        await session.execute(update(Order).values(next_transition_at=None))
        await session.commit()


async def _place_one_order(session):
    ctx = await _make_ctx(session)
    await add_to_cart(session, ctx, D0001, 1)
    await session.commit()
    preview = await preview_order(session, ctx)
    await session.commit()
    await record_approval(session, ctx, preview.confirmation_id)
    await session.commit()
    order = await place_order(session, ctx, preview.confirmation_id)
    await session.commit()
    return ctx, order.id


async def _backdate(session_factory, order_id):
    async with session_factory() as session:
        await session.execute(
            update(Order)
            .where(Order.id == order_id)
            .values(next_transition_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        )
        await session.commit()


async def _status_and_history(session_factory, order_id):
    async with session_factory() as session:
        order = await session.get(Order, order_id)
        status, next_at = order.status, order.next_transition_at
        history = (
            await session.execute(
                select(OrderStatusHistory.to_status)
                .where(OrderStatusHistory.order_id == order_id)
                .order_by(OrderStatusHistory.created_at.asc(), OrderStatusHistory.id.asc())
            )
        ).scalars().all()
        return status, next_at, list(history)


def test_one_step_per_tick_full_chain_and_restart_recovery():
    async def _run():
        factory = get_session_factory()
        async with factory() as session:
            await _park_all_orders(factory)
            _ctx, order_id = await _place_one_order(session)

        status, next_at, history = await _status_and_history(factory, order_id)
        assert status == "PLACED" and next_at is not None and history == ["PLACED"]

        # long overdue still advances exactly one step
        await _backdate(factory, order_id)
        assert await run_once(factory) == 1
        status, next_at, history = await _status_and_history(factory, order_id)
        assert (status, history) == ("ACCEPTED", ["PLACED", "ACCEPTED"])
        assert next_at is not None and next_at > datetime.now(timezone.utc)

        # not due anymore -> no-op
        assert await run_once(factory) == 0

        # simulated restart: drop cached engine/factory, state is persisted
        reset_engine()
        factory2 = get_session_factory()
        for expected in ("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
            await _backdate(factory2, order_id)
            assert await run_once(factory2) == 1
            status, next_at, _h = await _status_and_history(factory2, order_id)
            assert status == expected
        status, next_at, history = await _status_and_history(factory2, order_id)
        assert history == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        assert next_at is None
        assert await run_once(factory2) == 0  # terminal never advances

    asyncio.run(_run())


def test_cancelled_order_never_advances():
    async def _run():
        factory = get_session_factory()
        async with factory() as session:
            await _park_all_orders(factory)
            ctx, order_id = await _place_one_order(session)
            await cancel_order(session, ctx, order_id)
            await session.commit()
        await _backdate(factory, order_id)  # stale due time must be ignored
        assert await run_once(factory) == 0
        status, _next, history = await _status_and_history(factory, order_id)
        assert status == "CANCELLED"
        assert history == ["PLACED", "CANCELLED"]

    asyncio.run(_run())


def test_concurrent_ticks_advance_each_order_once():
    async def _run():
        factory = get_session_factory()
        order_ids = []
        async with factory() as session:
            await _park_all_orders(factory)
            for _ in range(3):
                _ctx, oid = await _place_one_order(session)
                order_ids.append(oid)
        for oid in order_ids:
            await _backdate(factory, oid)
        results = await asyncio.gather(run_once(factory), run_once(factory))
        assert sum(results) == 3
        for oid in order_ids:
            status, _next, history = await _status_and_history(factory, oid)
            assert status == "ACCEPTED"
            assert history == ["PLACED", "ACCEPTED"]  # no duplicates

    asyncio.run(_run())
