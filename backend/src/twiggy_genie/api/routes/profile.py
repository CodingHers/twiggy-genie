"""Protected profile read/update routes (/api/profile)."""

from fastapi import Depends, HTTPException

from twiggy_genie.api.schemas.auth import ProfileResponse, ProfileUpdateRequest
from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.dependencies import get_user_context, require_csrf
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.services.profiles import update_profile


def _response(ctx: UserContext) -> ProfileResponse:
    return ProfileResponse(
        diet=ctx.diet,
        allergens=sorted(ctx.allergens),
        city=ctx.city,
        address_line=ctx.address_line,
        default_budget_paise=ctx.default_budget_paise,
        profile_version=ctx.profile_version,
    )


async def get_profile_route(
    ctx: UserContext = Depends(get_user_context),
) -> ProfileResponse:
    return _response(ctx)


async def update_profile_route(
    payload: ProfileUpdateRequest,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> ProfileResponse:
    async with get_session_factory()() as session:
        try:
            profile = await update_profile(
                session,
                ctx.user_id,
                diet=payload.diet,
                allergens=payload.allergens,
                city=payload.city,
                address_line=payload.address_line,
                default_budget_rupees=payload.default_budget_rupees,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await session.commit()
        return ProfileResponse(
            diet=profile.diet,
            allergens=list(profile.allergens),
            city=profile.city,
            address_line=profile.address_line,
            default_budget_paise=profile.default_budget_paise,
            profile_version=profile.profile_version,
        )
