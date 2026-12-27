"""The eight MCP tools (DEC-014). Thin adapters over shared services:
no business rules duplicated here, identity only from the verified
token subject, domain errors normalised to ToolError.
"""

import uuid
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from twiggy_genie.auth.context import UserContext, build_context
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.domain.exceptions import CommerceError
from twiggy_genie.domain.rules import allergen_conflict, diet_allows
from twiggy_genie.mcp.schemas import (
    CartOut,
    DishOut,
    HistoryEntryOut,
    OrderOut,
    PreviewItemOut,
    PreviewOut,
    RestaurantOut,
    TrackOrderOut,
)
from twiggy_genie.services.cart import CartView, add_to_cart, view_cart
from twiggy_genie.services.checkout import place_order, preview_order
from twiggy_genie.services.menus import get_menu
from twiggy_genie.services.orders import cancel_order, track_order
from twiggy_genie.services.profiles import get_profile
from twiggy_genie.services.restaurants import (
    RestaurantResult,
    get_city_centroid,
    search_restaurant_results,
)


def _subject_id() -> uuid.UUID:
    token = get_access_token()
    if token is None or not token.subject:
        raise ToolError("authentication required")
    try:
        return uuid.UUID(token.subject)
    except ValueError as exc:
        raise ToolError("authentication required") from exc


async def _ctx(session, user_id: uuid.UUID) -> UserContext:
    profile = await get_profile(session, user_id)
    if profile is None:
        raise ToolError("profile not found for authenticated user")
    # DEC-017: server-derived ETA point = dataset city centroid proxy.
    centroid = await get_city_centroid(session, profile.city)
    if centroid is not None:
        user_lat, user_lng, eta_basis = centroid[0], centroid[1], "city_centroid_proxy"
    else:
        user_lat = user_lng = None
        eta_basis = "travel_unavailable"
    return build_context(
        user_id=user_id,
        diet=profile.diet,
        allergens=profile.allergens,
        city=profile.city,
        address_line=profile.address_line,
        default_budget_paise=profile.default_budget_paise,
        profile_version=profile.profile_version,
        user_lat=user_lat,
        user_lng=user_lng,
        eta_basis=eta_basis,
    )


def _restaurant_out(result: RestaurantResult) -> RestaurantOut:
    r = result.restaurant
    return RestaurantOut(
        id=r.id, name=r.name, city=r.city, cuisine=r.cuisine,
        description=r.description, lat=r.lat, lng=r.lng,
        rating=float(r.rating) if r.rating is not None else None,
        open_hours=r.open_hours, is_open=r.is_open, price_band=r.price_band,
        eta_minutes=result.eta_minutes,
        travel_minutes=result.travel_minutes,
        eta_basis=result.eta_basis,
    )


def _dish_out(d: Dish, ctx: UserContext) -> DishOut:
    return DishOut(
        id=d.id, restaurant_id=d.restaurant_id, name=d.name,
        veg_type=d.veg_type, jain_friendly=d.jain_friendly,
        spice_level=d.spice_level, allergens=list(d.allergens),
        price_paise=d.price_paise, price=d.price_paise / 100,
        diet_ok=diet_allows(ctx.diet, d.veg_type, d.jain_friendly),
        allergen_conflict=allergen_conflict(ctx.allergens, d.allergens),
        prep_minutes=d.prep_minutes,
        rating=float(d.rating) if d.rating is not None else None,
    )


def _cart_out(view: CartView) -> CartOut:
    return CartOut(
        cart_id=view.cart_id,
        restaurant_id=view.restaurant_id,
        items=[
            {
                "dish_id": line.dish_id,
                "name": line.name,
                "restaurant_id": line.restaurant_id,
                "unit_price_paise": line.unit_price_paise,
                "quantity": line.quantity,
                "line_total_paise": line.line_total_paise,
                "prep_minutes": line.prep_minutes,
            }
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


def _order_out(order) -> OrderOut:
    return OrderOut(
        id=str(order.id), status=order.status,
        restaurant_id=order.restaurant_id, total_paise=order.total_paise,
        fee_paise=order.fee_paise, tax_paise=order.tax_paise,
        created_at=order.created_at,
    )


def _parse_order_id(order_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(order_id)
    except ValueError as exc:
        raise ToolError("invalid order_id") from exc


def register_tools(mcp: MCPServer) -> None:
    @mcp.tool(name="search_restaurants")
    async def search_restaurants_tool(
        city: str | None = None,
        cuisine: str | None = None,
        min_rating: float | None = None,
        price_band: Annotated[int | None, Field(default=None, ge=1, le=4)] = None,
        veg_only: bool = False,
        max_price_paise: Annotated[int | None, Field(default=None, gt=0)] = None,
        max_eta_minutes: Annotated[int | None, Field(default=None, gt=0)] = None,
    ) -> list[RestaurantOut]:
        """Search restaurants (all matching, open first, includes closed flagged is_open).

        veg_only/max_price_paise keep only restaurants with at least one dish
        the caller may eat (diet-compatible, allergen-free, under the cap).
        Each result carries eta_minutes/travel_minutes/eta_basis (DEC-017).
        """
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                rows = await search_restaurant_results(
                    session, ctx, city=city, cuisine=cuisine,
                    min_rating=min_rating, price_band=price_band,
                    veg_only=veg_only, max_price_paise=max_price_paise,
                    max_eta_minutes=max_eta_minutes,
                    # WU-8: DEC-012 "all matching" — the catalogue has 120
                    # restaurants, so the MCP default must not truncate.
                    limit=120,
                )
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return [_restaurant_out(r) for r in rows]

    @mcp.tool(name="get_menu")
    async def get_menu_tool(restaurant_id: str) -> list[DishOut]:
        """Return the full menu for a restaurant."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                dishes = await get_menu(session, ctx, restaurant_id)
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return [_dish_out(d, ctx) for d in dishes]

    @mcp.tool(name="add_to_cart")
    async def add_to_cart_tool(
        # WU-8: quantity defaults to 1 so "add D0001" without a quantity
        # works; all diet/allergen/budget checks still run in the service.
        dish_id: str, quantity: Annotated[int, Field(default=1, ge=1, le=50)] = 1
    ) -> CartOut:
        """Add a dish to the caller's cart (diet/allergen/availability enforced)."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                view = await add_to_cart(session, ctx, dish_id, quantity)
                await session.commit()
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return _cart_out(view)

    @mcp.tool(name="view_cart")
    async def view_cart_tool() -> CartOut:
        """Return the caller's current cart with authoritative totals."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            return _cart_out(await view_cart(session, ctx))

    @mcp.tool(name="preview_order")
    async def preview_order_tool(
        max_total_paise: Annotated[int | None, Field(default=None, gt=0)] = None,
    ) -> PreviewOut:
        """Create a checkout preview; returns a one-time confirmation_id (preview is not consent)."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                preview = await preview_order(
                    session, ctx, max_total_paise=max_total_paise
                )
                await session.commit()
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return PreviewOut(
                confirmation_id=preview.confirmation_id,
                expires_at=preview.expires_at,
                restaurant_id=preview.restaurant_id,
                items=[PreviewItemOut(**item) for item in preview.items],
                subtotal_paise=preview.totals.subtotal_paise,
                fee_paise=preview.totals.fee_paise,
                tax_paise=preview.totals.tax_paise,
                total_paise=preview.totals.total_paise,
                high_value=preview.high_value,
                cart_version=preview.cart_version,
                profile_version=preview.profile_version,
                eta_minutes=preview.eta_minutes,
                travel_unavailable=preview.travel_unavailable,
                eta_basis=preview.eta_basis,
            )

    @mcp.tool(name="place_order")
    async def place_order_tool(
        confirmation_id: str, high_value_ack: bool = False
    ) -> OrderOut:
        """Place an order from a preview confirmation (DEC-011 external semantics)."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                order = await place_order(
                    session, ctx, confirmation_id,
                    allow_implicit_approval=True,
                    high_value_ack=high_value_ack,
                )
                await session.commit()
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return _order_out(order)

    @mcp.tool(name="track_order")
    async def track_order_tool(order_id: str) -> TrackOrderOut:
        """Track the caller's order status and history."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                view = await track_order(session, ctx, _parse_order_id(order_id))
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return TrackOrderOut(
                order=_order_out(view.order),
                history=[
                    HistoryEntryOut(
                        from_status=h.from_status, to_status=h.to_status,
                        reason=h.reason, created_at=h.created_at,
                    )
                    for h in view.history
                ],
            )

    @mcp.tool(name="cancel_order")
    async def cancel_order_tool(order_id: str) -> OrderOut:
        """Cancel the caller's order if its status still allows cancellation."""
        async with get_session_factory()() as session:
            ctx = await _ctx(session, _subject_id())
            try:
                order = await cancel_order(session, ctx, _parse_order_id(order_id))
                await session.commit()
            except CommerceError as exc:
                raise ToolError(str(exc)) from exc
            return _order_out(order)
