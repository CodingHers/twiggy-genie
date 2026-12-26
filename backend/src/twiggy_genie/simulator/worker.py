"""Simulator worker: claims due orders and advances one step per tick.

Persisted order state is authoritative. The loop never holds row locks
while sleeping, commits once per batch, and is single-process only
(multi-replica fan-out via LISTEN/NOTIFY is deferred, DEC-010).
"""

import asyncio
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy_genie.db.models.order import Order, OrderStatusHistory
from twiggy_genie.simulator.state_machine import TRANSITIONS, next_status

log = structlog.get_logger(__name__)

BATCH_SIZE = 20


def delays_from_settings(settings) -> dict[str, int]:
    """Per-status delay before advancing, keyed by the status being left."""
    return {
        "PLACED": settings.order_accepted_delay_seconds,
        "ACCEPTED": settings.order_preparing_delay_seconds,
        "PREPARING": settings.order_out_for_delivery_delay_seconds,
        "OUT_FOR_DELIVERY": settings.order_delivered_delay_seconds,
    }


async def run_once(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    now: datetime | None = None,
    delays_seconds: dict[str, int] | None = None,
) -> int:
    """Advance each due order exactly one step. Returns orders advanced."""
    if delays_seconds is None:
        from twiggy_genie.core.config import get_settings

        delays_seconds = delays_from_settings(get_settings())
    moment = now or datetime.now(timezone.utc)

    async with session_factory() as session:
        stmt = (
            select(Order)
            .where(
                Order.status.in_(list(TRANSITIONS)),
                Order.next_transition_at.is_not(None),
                Order.next_transition_at <= moment,
            )
            .order_by(Order.next_transition_at.asc(), Order.id.asc())
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        orders = list((await session.execute(stmt)).scalars().all())
        advanced = 0
        for order in orders:
            nxt = next_status(order.status)
            if nxt is None:
                continue
            previous = order.status
            order.status = nxt
            delay = delays_seconds.get(previous)
            if nxt == "DELIVERED" or delay is None:
                order.next_transition_at = None
            else:
                order.next_transition_at = moment + timedelta(seconds=delay)
            session.add(
                OrderStatusHistory(
                    order_id=order.id,
                    from_status=previous,
                    to_status=nxt,
                    reason="simulator",
                )
            )
            advanced += 1
        await session.commit()
        return advanced


async def run_loop(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    poll_seconds: float,
    stop_event: asyncio.Event,
    delays_seconds: dict[str, int] | None = None,
) -> None:
    """Poll until stop_event is set. DB errors are logged, never fatal."""
    while not stop_event.is_set():
        try:
            await run_once(session_factory, delays_seconds=delays_seconds)
        except Exception as exc:  # keep the loop alive across transient DB errors
            log.warning("simulator_tick_failed", error=str(exc))
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except TimeoutError:
            continue
