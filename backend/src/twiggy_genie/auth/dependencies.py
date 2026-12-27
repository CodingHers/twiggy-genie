"""FastAPI dependency that builds the request-scoped UserContext.

Two credential paths (DEC-019), checked in order:
1. ``Authorization: Bearer`` — evaluator/programmatic clients (unchanged).
2. Browser session cookie — human UI sessions (see auth.sessions).

Header/cookie parsing happens before any DB access where possible, so
missing/malformed credentials always produce 401 (never a 500 from
unconfigured settings). Identity comes only from server-side token or
session lookup — never from query parameters, bodies, or cookies other
than the session id itself.

``require_csrf`` layers CSRF protection onto state-changing UI routes:
cookie-authenticated writes must present the ``X-CSRF-Token`` header
issued at login/signup; bearer-authenticated writes (non-browser
clients, which browsers cannot forge) are exempt.
"""

import secrets
import uuid

from fastapi import Depends, HTTPException, Request

from twiggy_genie.auth.context import UserContext, build_context
from twiggy_genie.auth.sessions import validate_session
from twiggy_genie.auth.tokens import hash_token, validate_token
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.user import UserProfile
from twiggy_genie.services.profiles import get_profile
from twiggy_genie.services.restaurants import get_city_centroid


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="missing or invalid bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _build_context(session, user_id: uuid.UUID, profile: UserProfile) -> UserContext:
    # DEC-017: same server-derived ETA proxy point on every auth path.
    centroid = await get_city_centroid(session, profile.city)
    if centroid is not None:
        user_lat, user_lng, eta_basis = (
            centroid[0], centroid[1], "city_centroid_proxy"
        )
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


async def get_user_context(request: Request) -> UserContext:
    from twiggy_genie.db.session import get_session_factory

    authorization = request.headers.get("Authorization")
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization.removeprefix("Bearer ").strip()
        if not raw_token:
            raise _unauthorized()
        async with get_session_factory()() as session:
            record = await validate_token(session, raw_token)
            if record is None:
                raise _unauthorized()
            profile = await get_profile(session, record.user_id)
            if profile is None:
                raise _unauthorized()
            request.state.auth_via = "bearer"
            return await _build_context(session, record.user_id, profile)
    if authorization:
        raise _unauthorized()

    try:
        settings = get_settings()
    except Exception:
        raise _unauthorized() from None
    raw_session = request.cookies.get(settings.browser_cookie_name)
    if not raw_session:
        raise _unauthorized()
    async with get_session_factory()() as session:
        row = await validate_session(session, raw_session)
        if row is None:
            raise _unauthorized()
        profile = await get_profile(session, row.user_id)
        if profile is None:
            raise _unauthorized()
        request.state.auth_via = "session"
        request.state.browser_session_pk = row.id
        request.state.csrf_hash = row.csrf_hash
        return await _build_context(session, row.user_id, profile)


async def require_csrf(
    request: Request,
    ctx: UserContext = Depends(get_user_context),
) -> UserContext:
    if getattr(request.state, "auth_via", None) == "session":
        token = request.headers.get("x-csrf-token", "")
        expected = getattr(request.state, "csrf_hash", None)
        if (
            not token
            or not expected
            or not secrets.compare_digest(hash_token(token), expected)
        ):
            raise HTTPException(status_code=403, detail="invalid csrf token")
    return ctx
