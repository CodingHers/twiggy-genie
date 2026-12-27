"""UI order REST routes (DEC-020): list, detail, cancel.

Ownership is enforced in the shared services (cross-user access is a
uniform 404). Cancel is a cookie-CSRF-guarded write; reads need any
valid auth (bearer or browser session).
"""

import uuid

from fastapi import Depends, HTTPException, Query
from typing import Annotated

from twiggy_genie.api.schemas.orders import (
    HistoryEntryOut,
    OrderDetailResponse,
    OrderItemOut,
    OrderOut,
)
from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.dependencies import get_user_context, require_csrf
from twiggy_genie.db.models.order import Order
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.domain.exceptions import ConflictError, NotFoundError, RuleViolationError
from twiggy_genie.services.orders import cancel_order, get_order_detail, list_orders


def _parse_order_id(order_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid order_id") from exc


def _order_out(order: Order) -> OrderOut:
    return OrderOut(
        id=str(order.id),
        status=order.status,
        restaurant_id=order.restaurant_id,
        total_paise=order.total_paise,
        fee_paise=order.fee_paise,
        tax_paise=order.tax_paise,
        created_at=order.created_at,
    )


async def list_orders_route(
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ctx: UserContext = Depends(get_user_context),
) -> list[OrderOut]:
    async with get_session_factory()() as session:
        orders = await list_orders(session, ctx, limit=limit)
        return [_order_out(o) for o in orders]


async def get_order_route(
    order_id: str,
    ctx: UserContext = Depends(get_user_context),
) -> OrderDetailResponse:
    async with get_session_factory()() as session:
        try:
            order, items, history = await get_order_detail(
                session, ctx, _parse_order_id(order_id)
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return OrderDetailResponse(
            order=_order_out(order),
            items=[
                OrderItemOut(
                    dish_id=i.dish_id,
                    name=i.name,
                    unit_price_paise=i.unit_price_paise,
                    quantity=i.quantity,
                    line_total_paise=i.line_total_paise,
                )
                for i in items
            ],
            history=[
                HistoryEntryOut(
                    from_status=h.from_status,
                    to_status=h.to_status,
                    reason=h.reason,
                    created_at=h.created_at,
                )
                for h in history
            ],
        )


async def cancel_order_route(
    order_id: str,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> OrderOut:
    async with get_session_factory()() as session:
        try:
            order = await cancel_order(session, ctx, _parse_order_id(order_id))
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RuleViolationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await session.commit()
        return _order_out(order)
