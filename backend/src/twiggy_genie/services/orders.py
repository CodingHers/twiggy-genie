"""Order tracking and cancellation (DEC-009 cancellation policy)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.db.models.order import Order, OrderStatusHistory
from twiggy_genie.domain.exceptions import ConflictError, NotFoundError

# DEC-009 working policy: cancellable only before preparation starts.
_CANCELLABLE = ("PLACED", "ACCEPTED")


@dataclass(frozen=True)
class OrderView:
    order: Order
    history: list[OrderStatusHistory]


async def _owned_order(session: AsyncSession, ctx: UserContext, order_id, *, lock: bool = False) -> Order:
    stmt = select(Order).where(Order.id == order_id)
    if lock:
        stmt = stmt.with_for_update()
    order = (await session.execute(stmt)).scalar_one_or_none()
    if order is None or order.user_id != ctx.user_id:
        raise NotFoundError("order not found")
    return order


async def track_order(session: AsyncSession, ctx: UserContext, order_id: uuid.UUID) -> OrderView:
    order = await _owned_order(session, ctx, order_id)
    history = (
        await session.execute(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order.id)
            .order_by(OrderStatusHistory.created_at.asc(), OrderStatusHistory.id.asc())
        )
    ).scalars().all()
    return OrderView(order=order, history=list(history))


async def cancel_order(session: AsyncSession, ctx: UserContext, order_id: uuid.UUID) -> Order:
    order = await _owned_order(session, ctx, order_id, lock=True)
    if order.status not in _CANCELLABLE:
        raise ConflictError(
            f"order in status {order.status} can no longer be cancelled"
        )
    previous = order.status
    order.status = "CANCELLED"
    order.next_transition_at = None
    session.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=previous,
            to_status="CANCELLED",
            reason="cancelled_by_user",
        )
    )
    await session.flush()
    return order
