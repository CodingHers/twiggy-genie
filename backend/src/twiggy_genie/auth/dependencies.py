"""FastAPI dependency that builds the request-scoped UserContext.

Header parsing happens before any DB access, so missing/malformed
credentials always produce 401 (never a 500 from unconfigured settings).
Identity comes only from the bearer-token lookup -- never from query
parameters, bodies, or model/tool-supplied values.
"""

from fastapi import HTTPException, Request

from twiggy_genie.auth.context import UserContext, build_context
from twiggy_genie.auth.tokens import validate_token
from twiggy_genie.services.profiles import get_profile
from twiggy_genie.services.restaurants import get_city_centroid


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="missing or invalid bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_user_context(request: Request) -> UserContext:
    authorization = request.headers.get("Authorization")
    if not authorization or not authorization.startswith("Bearer "):
        raise _unauthorized()
    raw_token = authorization.removeprefix("Bearer ").strip()
    if not raw_token:
        raise _unauthorized()

    from twiggy_genie.db.session import get_session_factory

    async with get_session_factory()() as session:
        record = await validate_token(session, raw_token)
        if record is None:
            raise _unauthorized()
        profile = await get_profile(session, record.user_id)
        if profile is None:
            raise _unauthorized()
        # DEC-017: same server-derived ETA proxy point as the MCP layer.
        centroid = await get_city_centroid(session, profile.city)
        if centroid is not None:
            user_lat, user_lng, eta_basis = (
                centroid[0], centroid[1], "city_centroid_proxy"
            )
        else:
            user_lat = user_lng = None
            eta_basis = "travel_unavailable"
        return build_context(
            user_id=record.user_id,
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
