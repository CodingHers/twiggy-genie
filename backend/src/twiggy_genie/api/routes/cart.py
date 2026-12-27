"""UI cart REST routes (DEC-020).

Read: any authenticated caller. Writes: CSRF-guarded when cookie
authenticated (bearer exempt) via require_csrf. All mutations go
through the shared cart service, so diet/allergen/budget/one-
restaurant rules and confirmation invalidation apply identically to
the MCP path.
"""

from fastapi import Depends, HTTPException

from twiggy_genie.api.schemas.cart import (
    CartItemSetRequest,
    CartLineOut,
    CartResponse,
)
from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.dependencies import get_user_context, require_csrf
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.domain.exceptions import (
    CommerceError,
    ConflictError,
    NotFoundError,
    RuleViolationError,
)
from twiggy_genie.services.cart import (
    CartView,
    clear_cart_items,
    get_cart,
    remove_item,
    set_item_quantity,
    view_cart,
)


def _http_error(exc: CommerceError) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


def _response(view: CartView) -> CartResponse:
    return CartResponse(
        cart_id=view.cart_id,
        restaurant_id=view.restaurant_id,
        items=[
            CartLineOut(
                dish_id=line.dish_id,
                name=line.name,
                restaurant_id=line.restaurant_id,
                unit_price_paise=line.unit_price_paise,
                quantity=line.quantity,
                line_total_paise=line.line_total_paise,
                prep_minutes=line.prep_minutes,
            )
            for line in view.items
        ],
        subtotal_paise=view.totals.subtotal_paise,
        fee_paise=view.totals.fee_paise,
        tax_paise=view.totals.tax_paise,
        total_paise=view.totals.total_paise,
        cart_version=view.cart_version,
        eta_minutes=view.eta_minutes,
        travel_unavailable=view.travel_unavailable,
        eta_basis=view.eta_basis,
    )


async def get_cart_route(
    ctx: UserContext = Depends(get_user_context),
) -> CartResponse:
    async with get_session_factory()() as session:
        return _response(await view_cart(session, ctx))


async def patch_cart_item_route(
    payload: CartItemSetRequest,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> CartResponse:
    async with get_session_factory()() as session:
        try:
            view = await set_item_quantity(
                session, ctx, payload.dish_id, payload.quantity
            )
        except (NotFoundError, ConflictError, RuleViolationError) as exc:
            raise _http_error(exc) from exc
        await session.commit()
        return _response(view)


async def delete_cart_item_route(
    dish_id: str,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> CartResponse:
    async with get_session_factory()() as session:
        try:
            view = await remove_item(session, ctx, dish_id)
        except (NotFoundError, ConflictError, RuleViolationError) as exc:
            raise _http_error(exc) from exc
        await session.commit()
        return _response(view)


async def clear_cart_route(
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> CartResponse:
    async with get_session_factory()() as session:
        cart = await get_cart(session, ctx.user_id)
        if cart is not None:
            await clear_cart_items(session, cart)
            await session.commit()
        return _response(await view_cart(session, ctx))
