"""Checkout: preview -> explicit approval -> atomic placement.

Services flush only; callers (REST routes / MCP adapters / tests) own
commit/rollback, which is what makes placement atomic.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.context import UserContext
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.cart import Cart
from twiggy_genie.db.models.confirmation import OrderApproval, OrderConfirmation
from twiggy_genie.db.models.order import Order, OrderItem, OrderStatusHistory
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.domain.exceptions import ConflictError, NotFoundError, RuleViolationError
from twiggy_genie.domain.rules import (
    Totals,
    compute_totals,
    effective_max_total_paise,
    estimate_eta,
    is_high_value,
)
from twiggy_genie.services.cart import (
    get_cart,
    invalidate_pending_confirmations,
    load_cart_lines,
    validate_dish_for_cart,
)


@dataclass(frozen=True)
class PreviewResult:
    confirmation_id: str  # raw value, returned ONCE; only its hash is stored
    expires_at: datetime
    totals: Totals
    high_value: bool
    cart_version: int
    profile_version: int
    restaurant_id: str
    eta_minutes: int
    travel_unavailable: bool
    items: list[dict]
    eta_basis: str = "travel_unavailable"


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _locked_cart(session: AsyncSession, ctx: UserContext) -> Cart:
    cart = await get_cart(session, ctx.user_id, lock=True)
    if cart is None:
        raise ConflictError("cart is empty")
    return cart


async def _validated_lines(session: AsyncSession, ctx: UserContext, cart: Cart):
    pairs = await load_cart_lines(session, cart)
    if not pairs:
        raise ConflictError("cart is empty")
    restaurant = await session.get(Restaurant, cart.restaurant_id)
    for _item, dish in pairs:
        validate_dish_for_cart(ctx, dish, restaurant)
    totals = compute_totals([(d.price_paise, i.quantity) for i, d in pairs])
    return pairs, restaurant, totals


async def preview_order(
    session: AsyncSession, ctx: UserContext, *, max_total_paise: int | None = None
) -> PreviewResult:
    cart = await _locked_cart(session, ctx)
    pairs, restaurant, totals = await _validated_lines(session, ctx, cart)
    # DEC-017: hard cap = stricter of the explicit preview maximum and the
    # profile budget.
    cap = effective_max_total_paise(max_total_paise, ctx.default_budget_paise)
    if cap is not None and totals.total_paise > cap:
        raise RuleViolationError(
            f"cart total {totals.total_paise} exceeds maximum {cap}"
        )

    await invalidate_pending_confirmations(session, cart.id)

    items = [
        {
            "dish_id": dish.id,
            "name": dish.name,
            "unit_price_paise": dish.price_paise,
            "quantity": item.quantity,
            "line_total_paise": dish.price_paise * item.quantity,
        }
        for item, dish in sorted(pairs, key=lambda p: p[1].id)
    ]
    snapshot = {
        "restaurant_id": restaurant.id,
        "items": items,
        "subtotal_paise": totals.subtotal_paise,
        "fee_paise": totals.fee_paise,
        "tax_paise": totals.tax_paise,
        "total_paise": totals.total_paise,
        "currency": "INR",
    }
    raw_id = secrets.token_urlsafe(32)
    expires_at = _now() + timedelta(minutes=get_settings().confirmation_ttl_minutes)
    session.add(
        OrderConfirmation(
            id=_hash(raw_id),
            user_id=ctx.user_id,
            cart_id=cart.id,
            restaurant_id=restaurant.id,
            cart_version=cart.version,
            profile_version=ctx.profile_version,
            snapshot=snapshot,
            total_paise=totals.total_paise,
            fee_paise=totals.fee_paise,
            tax_paise=totals.tax_paise,
            address_line=ctx.address_line,
            expires_at=expires_at,
        )
    )
    await session.flush()
    eta = estimate_eta(
        max(d.prep_minutes for _i, d in pairs),
        restaurant.lat,
        restaurant.lng,
        ctx.user_lat,
        ctx.user_lng,
        basis=ctx.eta_basis,
    )
    return PreviewResult(
        confirmation_id=raw_id,
        expires_at=expires_at,
        totals=totals,
        high_value=is_high_value(totals.total_paise),
        cart_version=cart.version,
        profile_version=ctx.profile_version,
        restaurant_id=restaurant.id,
        eta_minutes=eta.eta_minutes,
        travel_unavailable=eta.travel_unavailable,
        items=items,
        eta_basis=eta.basis,
    )


async def _owned_live_confirmation(
    session: AsyncSession, ctx: UserContext, raw_confirmation_id: str, *, lock: bool = False
) -> OrderConfirmation:
    stmt = select(OrderConfirmation).where(
        OrderConfirmation.id == _hash(raw_confirmation_id)
    )
    if lock:
        stmt = stmt.with_for_update()
    confirmation = (await session.execute(stmt)).scalar_one_or_none()
    if confirmation is None or confirmation.user_id != ctx.user_id:
        raise NotFoundError("confirmation not found")
    now = _now()
    if confirmation.consumed_at is not None:
        raise ConflictError("confirmation already consumed")
    if confirmation.invalidated_at is not None:
        raise ConflictError("confirmation invalidated by a later cart/profile change")
    if confirmation.expires_at <= now:
        raise ConflictError("confirmation expired")
    return confirmation


async def record_approval(
    session: AsyncSession,
    ctx: UserContext,
    raw_confirmation_id: str,
    *,
    high_value_ack: bool = False,
) -> OrderApproval:
    confirmation = await _owned_live_confirmation(session, ctx, raw_confirmation_id)
    cart = await get_cart(session, ctx.user_id)
    if cart is None or cart.version != confirmation.cart_version:
        raise ConflictError("cart changed since preview; preview again")
    if ctx.profile_version != confirmation.profile_version:
        raise ConflictError("profile changed since preview; preview again")
    live = (
        await session.execute(
            select(OrderApproval).where(
                OrderApproval.confirmation_id == confirmation.id,
                OrderApproval.consumed_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if live is not None:
        raise ConflictError("a live approval already exists for this confirmation")
    high = is_high_value(confirmation.total_paise)
    if high and not high_value_ack:
        raise RuleViolationError(
            "high-value acknowledgement required for orders above Rs 2,000"
        )
    approval = OrderApproval(
        confirmation_id=confirmation.id,
        user_id=ctx.user_id,
        expires_at=confirmation.expires_at,
        high_value_ack_at=_now() if (high and high_value_ack) else None,
    )
    session.add(approval)
    await session.flush()
    return approval


async def place_order(
    session: AsyncSession,
    ctx: UserContext,
    raw_confirmation_id: str,
    *,
    allow_implicit_approval: bool = False,
    high_value_ack: bool = False,
) -> Order:
    """Place an order for a previewed confirmation.

    Default (Genie/UI internal path): a live approval recorded via
    ``record_approval`` is required. MCP external path
    (``allow_implicit_approval=True``, DEC-011): the caller's explicit
    place invocation creates the approval record atomically here;
    high-value totals additionally require ``high_value_ack=True``.
    """
    confirmation = await _owned_live_confirmation(
        session, ctx, raw_confirmation_id, lock=True
    )
    approval = (
        await session.execute(
            select(OrderApproval)
            .where(
                OrderApproval.confirmation_id == confirmation.id,
                OrderApproval.consumed_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if approval is not None and approval.user_id != ctx.user_id:
        approval = None
    high = is_high_value(confirmation.total_paise)
    if approval is None:
        if not allow_implicit_approval:
            raise ConflictError("no live approval for this confirmation")
        if high and not high_value_ack:
            raise RuleViolationError(
                "high-value acknowledgement required for orders above Rs 2,000"
            )
        approval = OrderApproval(
            confirmation_id=confirmation.id,
            user_id=ctx.user_id,
            expires_at=confirmation.expires_at,
            high_value_ack_at=_now() if high else None,
        )
        session.add(approval)
        await session.flush()
    else:
        if approval.expires_at <= _now():
            raise ConflictError("approval expired")
        if high and approval.high_value_ack_at is None:
            if not (allow_implicit_approval and high_value_ack):
                raise RuleViolationError(
                    "high-value acknowledgement required for orders above Rs 2,000"
                )
            approval.high_value_ack_at = _now()
            await session.flush()

    cart = await _locked_cart(session, ctx)
    if cart.version != confirmation.cart_version:
        raise ConflictError("cart changed since preview; preview again")
    if ctx.profile_version != confirmation.profile_version:
        raise ConflictError("profile changed since preview; preview again")

    pairs, restaurant, totals = await _validated_lines(session, ctx, cart)
    if totals.total_paise != confirmation.total_paise:
        raise ConflictError("cart total changed since preview; preview again")
    # DEC-017 recheck: the profile-budget hard cap binds at placement too.
    cap = effective_max_total_paise(None, ctx.default_budget_paise)
    if cap is not None and totals.total_paise > cap:
        raise RuleViolationError(
            f"cart total {totals.total_paise} exceeds maximum {cap}"
        )

    from twiggy_genie.simulator.worker import delays_from_settings

    _settings = get_settings()
    _placed_delay = delays_from_settings(_settings)["PLACED"]
    order = Order(
        user_id=ctx.user_id,
        confirmation_id=confirmation.id,
        approval_id=approval.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total_paise=totals.total_paise,
        fee_paise=totals.fee_paise,
        tax_paise=totals.tax_paise,
        address_line=confirmation.address_line,
        # Simulator (Phase 5) advances from PLACED after this delay.
        next_transition_at=_now() + timedelta(seconds=_placed_delay),
    )
    session.add(order)
    await session.flush()
    for item, dish in pairs:
        session.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                restaurant_id=restaurant.id,
                name=dish.name,
                unit_price_paise=dish.price_paise,
                quantity=item.quantity,
                line_total_paise=dish.price_paise * item.quantity,
            )
        )
    session.add(
        OrderStatusHistory(
            order_id=order.id, from_status=None, to_status="PLACED",
            reason="order placed",
        )
    )
    confirmation.consumed_at = _now()
    approval.consumed_at = _now()
    for item, _dish in pairs:
        await session.delete(item)
    cart.restaurant_id = None
    cart.version += 1
    await session.flush()
    return order
