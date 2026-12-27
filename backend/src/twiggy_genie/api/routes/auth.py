"""POST /api/eval/token -- evaluator token issuance (gated, DEC-005).

Disabled by default (``eval_token_enabled=false``): while disabled the
endpoint responds 404 so it cannot be used as a public account-minting
endpoint. Rate limiting here is a simple in-memory per-IP window --
correct for a single-process MVP, not a distributed limiter.
"""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from twiggy_genie.api.schemas.auth import (
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    SignupRequest,
)
from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.dependencies import get_user_context, require_csrf
from twiggy_genie.auth.passwords import (
    hash_password,
    password_needs_rehash,
    verify_against_dummy,
    verify_password,
)
from twiggy_genie.auth.sessions import create_session, revoke_session
from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import Settings, get_settings
from twiggy_genie.db.models.browser_auth import BrowserSession, UserCredential
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.services.profiles import get_profile

RATE_LIMIT = 60  # requests per window per IP (ARCH §15.2 proposal)
RATE_WINDOW_SECONDS = 60

_hits: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(key: str, limit: int = RATE_LIMIT) -> bool:
    now = time.monotonic()
    bucket = _hits[key]
    while bucket and bucket[0] <= now - RATE_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= limit:
        return True
    bucket.append(now)
    return False


async def eval_token(payload: EvalTokenRequest, request: Request) -> EvalTokenResponse:
    try:
        settings = get_settings()
    except Exception:
        settings = None
    if settings is None or not settings.eval_token_enabled:
        raise HTTPException(status_code=404, detail="not found")

    client_ip = request.client.host if request.client else "unknown"
    if _rate_limited(f"eval:{client_ip}"):
        raise HTTPException(status_code=429, detail="rate limit exceeded")

    async with get_session_factory()() as session:
        user = User(is_eval=True)
        session.add(user)
        await session.flush()
        session.add(
            UserProfile(
                user_id=user.id,
                diet=payload.diet,
                allergens=list(payload.allergens),
                city=payload.city,
                default_budget_paise=(
                    rupees_to_paise(payload.budget) if payload.budget is not None else None
                ),
            )
        )
        await session.flush()
        raw_token = await issue_token(session, user.id, settings.token_expiry_minutes)
        await session.commit()
    return EvalTokenResponse(token=raw_token)


# --- DEC-019 (WU-3): password signup/login + browser sessions ---

AUTH_RATE_LIMIT = 20  # per minute per IP for signup/login (in-memory)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _set_session_cookie(
    response: Response, settings: Settings, raw_session: str, csrf_token: str | None = None
) -> None:
    response.set_cookie(
        key=settings.browser_cookie_name,
        value=raw_session,
        max_age=settings.browser_session_expiry_hours * 3600,
        path="/",
        httponly=True,
        secure=settings.app_env != "development",
        samesite="lax",
    )
    if csrf_token is not None:
        # DEC-024: JS-readable copy so the SPA can recover the CSRF token
        # after a page reload (the token itself is only a hash at rest).
        response.set_cookie(
            key="twiggy_csrf",
            value=csrf_token,
            max_age=settings.browser_session_expiry_hours * 3600,
            path="/",
            httponly=False,
            secure=settings.app_env != "development",
            samesite="lax",
        )


def _profile_response(profile: UserProfile, *, email: str | None, csrf_token: str | None) -> ProfileResponse:
    return ProfileResponse(
        diet=profile.diet,
        allergens=list(profile.allergens),
        city=profile.city,
        address_line=profile.address_line,
        default_budget_paise=profile.default_budget_paise,
        profile_version=profile.profile_version,
        email=email,
        csrf_token=csrf_token,
    )


async def signup(
    payload: SignupRequest, request: Request, response: Response
) -> ProfileResponse:
    settings = get_settings()
    if _rate_limited(f"signup:{_client_ip(request)}", limit=AUTH_RATE_LIMIT):
        raise HTTPException(status_code=429, detail="rate limit exceeded")
    async with get_session_factory()() as session:
        existing = (
            await session.execute(select(User).where(User.email == payload.email))
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="email already registered")
        user = User(is_eval=False, email=payload.email)
        session.add(user)
        await session.flush()
        profile = UserProfile(
            user_id=user.id,
            diet=payload.diet,
            allergens=list(payload.allergens),
            city=payload.city,
            address_line=payload.address_line,
            default_budget_paise=(
                rupees_to_paise(payload.budget) if payload.budget is not None else None
            ),
        )
        session.add(profile)
        await session.flush()
        session.add(
            UserCredential(
                user_id=user.id, password_hash=hash_password(payload.password)
            )
        )
        raw_session, csrf_token, _row = await create_session(
            session, user.id, expiry_hours=settings.browser_session_expiry_hours
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409, detail="email already registered"
            ) from exc
    _set_session_cookie(response, settings, raw_session, csrf_token)
    return _profile_response(profile, email=payload.email, csrf_token=csrf_token)


async def login(
    payload: LoginRequest, request: Request, response: Response
) -> ProfileResponse:
    settings = get_settings()
    if _rate_limited(f"login:{_client_ip(request)}", limit=AUTH_RATE_LIMIT):
        raise HTTPException(status_code=429, detail="rate limit exceeded")
    async with get_session_factory()() as session:
        user = (
            await session.execute(select(User).where(User.email == payload.email))
        ).scalar_one_or_none()
        credential = (
            await session.get(UserCredential, user.id) if user is not None else None
        )
        if credential is None or not verify_password(
            credential.password_hash, payload.password
        ):
            # Unknown email and wrong password are indistinguishable,
            # including timing (dummy verify on the unknown path).
            if credential is None:
                verify_against_dummy(payload.password)
            raise HTTPException(
                status_code=401, detail="invalid email or password"
            )
        if password_needs_rehash(credential.password_hash):
            credential.password_hash = hash_password(payload.password)
        profile = await get_profile(session, user.id)
        if profile is None:
            raise HTTPException(
                status_code=401, detail="invalid email or password"
            )
        raw_session, csrf_token, _row = await create_session(
            session, user.id, expiry_hours=settings.browser_session_expiry_hours
        )
        await session.commit()
    _set_session_cookie(response, settings, raw_session, csrf_token)
    return _profile_response(profile, email=user.email, csrf_token=csrf_token)


async def logout(
    request: Request,
    response: Response,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
) -> dict:
    settings = get_settings()
    if getattr(request.state, "auth_via", None) == "session":
        async with get_session_factory()() as session:
            row = await session.get(
                BrowserSession, request.state.browser_session_pk
            )
            if row is not None:
                await revoke_session(session, row)
                await session.commit()
    response.delete_cookie(key=settings.browser_cookie_name, path="/")
    response.delete_cookie(key="twiggy_csrf", path="/")
    return {"ok": True}


async def me(ctx: UserContext = Depends(get_user_context)) -> ProfileResponse:
    async with get_session_factory()() as session:
        user = await session.get(User, ctx.user_id)
        email = user.email if user is not None else None
    return ProfileResponse(
        diet=ctx.diet,
        allergens=sorted(ctx.allergens),
        city=ctx.city,
        address_line=ctx.address_line,
        default_budget_paise=ctx.default_budget_paise,
        profile_version=ctx.profile_version,
        email=email,
    )
