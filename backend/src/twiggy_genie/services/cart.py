"""Cart service. All functions flush only; the caller owns commit.

Rules enforced here (and re-enforced at preview/placement in
checkout.py): restaurant open, diet compatible, no allergen conflict,
single restaurant per cart, additive quantity with line cap 50.
Any cart mutation invalidates pending (unconsumed) confirmations.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.db.models.cart import Cart, CartItem
from twiggy_genie.db.models.confirmation import OrderConfirmation
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.domain.exceptions import ConflictError, NotFoundError, RuleViolationError
from twiggy_genie.domain.rules import (
    Totals,
    allergen_conflict,
    compute_totals,
    diet_allows,
    effective_max_total_paise,
    estimate_eta,
    is_orderable,
)

MAX_LINE_QUANTITY = 50


@dataclass(frozen=True)
class CartLine:
    dish_id: str
    name: str
    restaurant_id: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int
    prep_minutes: int


@dataclass(frozen=True)
class CartView:
    cart_id: str | None
    restaurant_id: str | None
    items: list[CartLine]
    totals: Totals
    cart_version: int
    eta_minutes: int | None
    travel_unavailable: bool
    eta_basis: str = "travel_unavailable"


def _budget_cap(ctx: UserContext) -> int | None:
    """DEC-017: profile budget is a hard cap (stricter explicit caps are
    applied at preview; see checkout.preview_order)."""
    return effective_max_total_paise(None, ctx.default_budget_paise)


async def _current_subtotal(session: AsyncSession, cart: Cart) -> int:
    pairs = await load_cart_lines(session, cart)
    return sum(dish.price_paise * item.quantity for item, dish in pairs)


def validate_dish_for_cart(ctx: UserContext, dish: Dish, restaurant: Restaurant) -> None:
    """Shared add/preview/placement guardrail check."""
    if not is_orderable(restaurant.is_open):
        raise RuleViolationError(f"restaurant {restaurant.id} is closed")
    if not diet_allows(ctx.diet, dish.veg_type, dish.jain_friendly):
        raise RuleViolationError(
            f"dish {dish.id} ({dish.veg_type}) is incompatible with diet {ctx.diet}"
        )
    if allergen_conflict(ctx.allergens, dish.allergens):
        raise RuleViolationError(
            f"dish {dish.id} contains a declared allergen {sorted(set(ctx.allergens) & set(dish.allergens))}"
        )


async def get_cart(
    session: AsyncSession, user_id, *, create: bool = False, lock: bool = False
) -> Cart | None:
    stmt = select(Cart).where(Cart.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    cart = (await session.execute(stmt)).scalar_one_or_none()
    if cart is None and create:
        cart = Cart(user_id=user_id)
        session.add(cart)
        await session.flush()
    return cart


async def invalidate_pending_confirmations(session: AsyncSession, cart_id) -> None:
    await session.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=datetime.now(timezone.utc))
    )


async def load_cart_lines(session: AsyncSession, cart: Cart) -> list[tuple[CartItem, Dish]]:
    stmt = (
        select(CartItem, Dish)
        .join(Dish, Dish.id == CartItem.dish_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(Dish.id.asc())
    )
    return [(item, dish) for item, dish in (await session.execute(stmt)).all()]


async def view_cart(session: AsyncSession, ctx: UserContext) -> CartView:
    cart = await get_cart(session, ctx.user_id)
    if cart is None:
        return CartView(None, None, [], compute_totals([]), 0, None, True)
    pairs = await load_cart_lines(session, cart)
    lines = [
        CartLine(
            dish_id=dish.id,
            name=dish.name,
            restaurant_id=dish.restaurant_id,
            unit_price_paise=dish.price_paise,
            quantity=item.quantity,
            line_total_paise=dish.price_paise * item.quantity,
            prep_minutes=dish.prep_minutes,
        )
        for item, dish in pairs
    ]
    totals = compute_totals([(l.unit_price_paise, l.quantity) for l in lines])
    eta_minutes = None
    travel_unavailable = True
    eta_basis = "travel_unavailable"
    if lines and cart.restaurant_id is not None:
        restaurant = await session.get(Restaurant, cart.restaurant_id)
        if restaurant is not None:
            eta = estimate_eta(
                max(l.prep_minutes for l in lines),
                restaurant.lat,
                restaurant.lng,
                ctx.user_lat,
                ctx.user_lng,
                basis=ctx.eta_basis,
            )
            eta_minutes = eta.eta_minutes
            travel_unavailable = eta.travel_unavailable
            eta_basis = eta.basis
    return CartView(
        cart_id=str(cart.id),
        restaurant_id=cart.restaurant_id,
        items=lines,
        totals=totals,
        cart_version=cart.version,
        eta_minutes=eta_minutes,
        travel_unavailable=travel_unavailable,
        eta_basis=eta_basis,
    )


def _validate_quantity(quantity: int, *, allow_zero: bool = False) -> None:
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise RuleViolationError("quantity must be an integer")
    low = 0 if allow_zero else 1
    if not low <= quantity <= MAX_LINE_QUANTITY:
        raise RuleViolationError(
            f"quantity must be between {low} and {MAX_LINE_QUANTITY}"
        )


async def add_to_cart(
    session: AsyncSession, ctx: UserContext, dish_id: str, quantity: int
) -> CartView:
    _validate_quantity(quantity)
    cart = await get_cart(session, ctx.user_id, create=True, lock=True)
    dish = await session.get(Dish, dish_id)
    if dish is None:
        raise NotFoundError(f"dish {dish_id!r} not found")
    restaurant = await session.get(Restaurant, dish.restaurant_id)
    validate_dish_for_cart(ctx, dish, restaurant)
    if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
        raise ConflictError(
            f"cart already contains dishes from {cart.restaurant_id}; "
            f"clear it before ordering from {dish.restaurant_id}"
        )
    cap = _budget_cap(ctx)
    if cap is not None:
        prospective = await _current_subtotal(session, cart) + quantity * dish.price_paise
        if prospective > cap:
            raise RuleViolationError(
                f"cart total would exceed maximum {cap} paise"
            )
    item = await session.get(CartItem, (cart.id, dish_id))
    new_quantity = quantity + (item.quantity if item else 0)
    if new_quantity > MAX_LINE_QUANTITY:
        raise RuleViolationError(
            f"line quantity would exceed {MAX_LINE_QUANTITY}"
        )
    if item is None:
        session.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish_id,
                restaurant_id=dish.restaurant_id,
                quantity=quantity,
            )
        )
    else:
        item.quantity = new_quantity
    cart.restaurant_id = dish.restaurant_id
    cart.version += 1
    await invalidate_pending_confirmations(session, cart.id)
    await session.flush()
    return await view_cart(session, ctx)


async def set_item_quantity(
    session: AsyncSession, ctx: UserContext, dish_id: str, quantity: int
) -> CartView:
    _validate_quantity(quantity, allow_zero=True)
    cart = await get_cart(session, ctx.user_id, lock=True)
    if cart is None:
        raise NotFoundError("cart not found")
    item = await session.get(CartItem, (cart.id, dish_id))
    if item is None:
        raise NotFoundError(f"dish {dish_id!r} is not in the cart")
    if quantity == 0:
        await session.delete(item)
    else:
        dish = await session.get(Dish, dish_id)
        restaurant = await session.get(Restaurant, dish.restaurant_id)
        validate_dish_for_cart(ctx, dish, restaurant)
        cap = _budget_cap(ctx)
        if cap is not None and quantity > item.quantity:
            # Increases are hard-capped (DEC-017); decreases/removals stay
            # allowed so a user can always trim an over-budget cart.
            prospective = (
                await _current_subtotal(session, cart)
                + (quantity - item.quantity) * dish.price_paise
            )
            if prospective > cap:
                raise RuleViolationError(
                    f"cart total would exceed maximum {cap} paise"
                )
        item.quantity = quantity
    cart.version += 1
    await invalidate_pending_confirmations(session, cart.id)
    await session.flush()
    # keep restaurant_id in sync when the cart empties
    remaining = await session.execute(
        select(CartItem.dish_id).where(CartItem.cart_id == cart.id).limit(1)
    )
    if remaining.first() is None:
        cart.restaurant_id = None
    await session.flush()
    return await view_cart(session, ctx)


async def remove_item(
    session: AsyncSession, ctx: UserContext, dish_id: str
) -> CartView:
    return await set_item_quantity(session, ctx, dish_id, 0)


async def clear_cart_items(session: AsyncSession, cart: Cart) -> None:
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    await session.flush()
